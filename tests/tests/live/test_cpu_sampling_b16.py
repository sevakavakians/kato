"""B16: collecting CPU metrics does not block the event loop.

psutil.cpu_percent(interval=0.1), called twice per collection (every 10 s),
blocked each worker's event loop for about 200 ms, delaying every request that
worker was serving.
"""

import statistics
import time

import pytest
from fixtures.livestack import expect_fixed, pin_all_workers

pytestmark = [pytest.mark.live, pytest.mark.bug("B16")]


def test_a_worker_answers_promptly_through_metric_collections(live_stack):
    workers = pin_all_workers(live_stack.base_url, live_stack.workers())
    worker = next(iter(workers.values()))
    for other in list(workers.values())[1:]:
        other.close()
    latencies = []
    try:
        deadline = time.monotonic() + 35  # spans at least three 10 s collections
        while time.monotonic() < deadline:
            started = time.monotonic()
            assert worker.request("GET", "/health").status_code == 200
            latencies.append((time.monotonic() - started) * 1000)
            time.sleep(0.05)
    finally:
        worker.close()
    slow = [round(ms) for ms in latencies if ms > 60]
    expect_fixed("B16", len(slow) <= 1,
                 f"{len(slow)} of {len(latencies)} requests to one worker took over 60 ms "
                 f"(median {statistics.median(latencies):.0f} ms): {sorted(slow)[-5:]}")
