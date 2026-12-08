"""Fixtures for live tests on the isolated kato-livetest stack.

These tests run only when KATO_TEST_TARGET=livetest (exported by
`tests/livestack/stack.sh env` and `./run_tests.sh --stack up|reuse`). On any
other target they are skipped. When the target claims to be the live-test stack
but is not, or is unsafe, the whole session stops: a live test must never run
against the deployment.
"""

import subprocess

import pytest
from fixtures.endpoints import get_endpoints
from fixtures.livestack import (
    KATO_CONTAINER,
    KatoLogs,
    LiveStack,
    block_deployment_ports,
    canary,
    verify_identity,
)


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "/tests/live/" in str(item.fspath):
            item.add_marker(pytest.mark.live)


@pytest.fixture(scope="session")
def live_stack():
    ep = get_endpoints()
    if ep.target != "livetest":
        pytest.skip("live tests need the isolated stack: ./run_tests.sh --stack up tests/tests/live/")
    problems = verify_identity(ep)
    if problems:
        pytest.exit("refusing to run live tests:\n  " + "\n  ".join(problems), returncode=3)
    return LiveStack(ep)


@pytest.fixture(scope="session")
def _faults_session(live_stack):
    from fixtures.faults import StackFaults

    faults = StackFaults()
    faults.heal_all()
    faults.baseline_grants = faults.show_grants()
    yield faults
    faults.heal_all()


@pytest.fixture
def faults(_faults_session, live_stack, request):
    """Store faults for one test; checks afterwards that nothing leaked."""
    yield _faults_session
    leaks = _faults_session.detect_leaks()
    _faults_session.heal_all()
    canary(live_stack)
    if leaks:
        pytest.fail("a store fault leaked past its test: " + "; ".join(leaks))


@pytest.fixture
def kato_logs(live_stack):
    return KatoLogs(KATO_CONTAINER)


@pytest.fixture(autouse=True)
def _no_deployment_connections(request):
    """While a live test runs, any connection to a deployment port fails."""
    if "live_stack" not in request.fixturenames:
        yield
        return
    with block_deployment_ports():
        yield


def pytest_report_header(config):
    ep = get_endpoints()
    if ep.target != "livetest":
        return None
    try:
        image = subprocess.run(
            ["docker", "inspect", KATO_CONTAINER, "--format",
             '{{.Config.Image}} {{index .Config.Labels "kato.livetest.source"}} {{.Image}}'],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:  # noqa: BLE001
        image = "?"
    return f"live-test stack: {ep.kato_base_url}  image: {image}"
