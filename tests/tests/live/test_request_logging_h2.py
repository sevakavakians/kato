"""Wave H2 (DECISION-068): per-request detail is logged at DEBUG, not INFO.

At the default INFO level every observe, learn and predict wrote several lines,
two with the full STM, one with the session config, two labelled "DEBUG
CONCURRENT". At production volume that buries startup, lifecycle and error
lines and rotates them out of the container log. The detail stays available at
LOG_LEVEL=DEBUG.
"""

import time
import uuid

import pytest
import requests
from fixtures.livestack import KatoLogs, expect_fixed, kato_variant, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("H2-LOGS")]

DETAIL_MARKERS = ("DEBUG CONCURRENT", "Extracted config", "with session config", "Session saved successfully with config")


def _traffic(base_url: str, canary: str) -> None:
    sid = requests.post(f"{base_url}/sessions", json={"node_id": new_node("test_h2_logs")},
                        timeout=30).json()["session_id"]
    requests.post(f"{base_url}/sessions/{sid}/config", json={"config": {"recall_threshold": 0.37}},
                  timeout=30).raise_for_status()
    for event in ([f"{canary}a", f"{canary}b"], [f"{canary}c"]):
        requests.post(f"{base_url}/sessions/{sid}/observe", json={"strings": event}, timeout=30).raise_for_status()
    requests.post(f"{base_url}/sessions/{sid}/learn", timeout=30).raise_for_status()
    requests.post(f"{base_url}/sessions/{sid}/observe", json={"strings": [f"{canary}a"]}, timeout=30).raise_for_status()
    requests.get(f"{base_url}/sessions/{sid}/predictions", timeout=30).raise_for_status()
    requests.delete(f"{base_url}/sessions/{sid}", timeout=30)


def _detail(logs: str, canary: str) -> list[str]:
    return [line for line in logs.splitlines()
            if canary in line or any(marker in line for marker in DETAIL_MARKERS)]


def test_info_logs_carry_no_request_payloads(live_stack):
    canary = f"h2canary{uuid.uuid4().hex[:6]}"
    logs = KatoLogs()
    mark = logs.mark()
    _traffic(live_stack.base_url, canary)
    time.sleep(1)
    lines = _detail(logs.since(mark), canary)
    expect_fixed("H2-LOGS", not lines,
                 f"{len(lines)} per-request detail lines at LOG_LEVEL=INFO, e.g. {[line[:160] for line in lines[:3]]}")


def test_debug_level_still_logs_the_detail(live_stack):
    canary = f"h2canary{uuid.uuid4().hex[:6]}"
    with kato_variant("h2-logs-debug", startup_timeout=90, LOG_LEVEL="DEBUG") as base_url:
        logs = KatoLogs("kato-livetest-var-h2-logs-debug")
        mark = logs.mark()
        _traffic(base_url, canary)
        time.sleep(1)
        lines = _detail(logs.since(mark), canary)
    assert any(canary in line for line in lines), "LOG_LEVEL=DEBUG no longer shows the request's STM"
