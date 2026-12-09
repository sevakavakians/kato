"""B17: /metrics/{name}?minutes=N returns N minutes of history, not N seconds."""

import time

import pytest
import requests
from fixtures.livestack import expect_fixed

pytestmark = [pytest.mark.live, pytest.mark.bug("B17")]


def test_minutes_means_minutes(live_stack):
    # Collections run every 10 s per worker; give each worker time for several.
    while requests.get(f"{live_stack.base_url}/health", timeout=10).json()["uptime_seconds"] < 45:
        time.sleep(2)
    resp = requests.get(f"{live_stack.base_url}/metrics/kato_cpu_usage_percent",
                        params={"minutes": 1}, timeout=10)
    points = resp.json().get("data_points", resp.json().get("time_series", [])) if resp.ok else []
    expect_fixed("B17", resp.status_code == 200 and len(points) >= 3,
                 f"minutes=1 returned {resp.status_code} with {len(points)} point(s): {resp.text[:200]}")
    oldest = min(p["timestamp"] for p in points)
    assert time.time() - oldest > 15, "the window should reach back more than 15 s"
