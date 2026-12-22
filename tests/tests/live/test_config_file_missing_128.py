"""Backlog item 128 (DECISION-104): a KATO_CONFIG_FILE that names no file stops KATO.

A mistyped KATO_CONFIG_FILE was skipped without a word, and KATO started on
the environment and defaults. KATO now refuses to start, naming the path.
"""

import os
import tempfile

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant

pytestmark = [pytest.mark.live, pytest.mark.bug("CFGF-128")]

IN_CONTAINER = "/config/kato.yaml"


def _start(name: str, **variant) -> tuple[bool, str, str]:
    """Start a variant; return (started, its logs if it never became healthy, what it answered)."""
    try:
        with kato_variant(name, startup_timeout=60, **variant) as base_url:
            return True, "", f" and answered /health {requests.get(f'{base_url}/health', timeout=10).status_code}"
    except RuntimeError as never_healthy:
        return False, str(never_healthy), ""


def test_a_config_file_that_names_no_file_stops_startup(live_stack):
    started, logs, seen = _start("cfgf128-missing", KATO_CONFIG_FILE=IN_CONTAINER)
    expect_fixed("CFGF-128", not started, f"KATO_CONFIG_FILE names no file, KATO started{seen}")
    assert IN_CONTAINER in logs and "not a file" in logs, \
        f"startup failed without naming the path:\n{logs[-1500:]}"


def test_a_config_file_that_exists_still_starts(live_stack):
    fd, path = tempfile.mkstemp(suffix=".yaml", prefix="kato-cfgf128-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write("environment: production\n")
        os.chmod(path, 0o644)
        with kato_variant("cfgf128-valid", startup_timeout=90, volumes=(f"{path}:{IN_CONTAINER}:ro",),
                          KATO_CONFIG_FILE=IN_CONTAINER) as base_url:
            assert requests.get(f"{base_url}/health", timeout=10).status_code == 200
    finally:
        os.unlink(path)
