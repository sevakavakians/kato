"""Checks on the active-sessions index and /sessions/count that survive churn.

/sessions/count is the size of one Redis SET shared by every KATO process on a
Redis, served from a per-process TTL cache by each uvicorn worker. Other tests
create and delete sessions at the same time (pytest-xdist, other containers on
the same Redis), so a test cannot predict the global count. It can check two
things exactly:

- membership: the sessions it created are in the index, and gone once deleted;
- agreement: once the cache TTL has elapsed, every worker's count equals the
  index size, read in a window in which the index did not move.
"""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

# RedisSessionManager.active_sessions_key (key_prefix "kato:session:").
ACTIVE_SESSIONS_INDEX = "kato:session:_active_index"


def read_count_over_fresh_connections(base_url: str, reads: int) -> list[int]:
    """GET /sessions/count `reads` times at once, each on a new connection.

    New connections spread the reads over the server's workers instead of
    reusing one kept-alive worker; sending them together keeps the window in
    which the index must stand still to a few milliseconds.
    """
    def read(_: int) -> int:
        resp = requests.get(f"{base_url}/sessions/count", timeout=5,
                            headers={"Connection": "close"})
        resp.raise_for_status()
        return resp.json()["active_session_count"]

    with ThreadPoolExecutor(max_workers=reads) as pool:
        return list(pool.map(read, range(reads)))


def every_worker_matches_index(read_counts: Callable[[], list[int]], redis_client,
                               settle: float, attempts: int = 8) -> int:
    """Return the count every worker reports once it matches the index.

    Each attempt waits `settle` (longer than the cache TTL), reads the index
    size, reads the count from every worker, and reads the index size again.
    It succeeds when the index did not move and every worker reported exactly
    that size. Other tests' churn is bursty, so a quiet window is retried for,
    bounded; a worker serving a stale or wrong count never matches and fails.
    """
    last = None
    for _ in range(attempts):
        time.sleep(settle)
        started = time.monotonic()
        before = redis_client.scard(ACTIVE_SESSIONS_INDEX)
        counts = read_counts()
        after = redis_client.scard(ACTIVE_SESSIONS_INDEX)
        window_ms = (time.monotonic() - started) * 1000
        if before == after and set(counts) == {before}:
            return before
        last = (before, after, sorted(set(counts)), f"{window_ms:.0f} ms")
    pytest.fail(
        f"no quiet window in {attempts} attempts in which every worker's /sessions/count "
        f"matched the index: last (index size before, after, worker reports, window) = {last}")
