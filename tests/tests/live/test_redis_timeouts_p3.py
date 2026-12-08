"""P3: a Redis that stops answering must not hold requests forever.

No Redis client in KATO set a socket timeout, so while Redis was paused (or
partitioned, or swapping) every request that touched it waited until Redis came
back. The live-test stack runs KATO with REDIS_SOCKET_TIMEOUT=5.
"""

import time

import pytest
import requests

from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("P3")]

CLIENT_TIMEOUT = 25.0  # well past the server's 5 s Redis timeout


def test_request_with_redis_paused_returns_instead_of_hanging(live_stack, faults):
    s = live_stack.session(new_node("test_p3"))
    assert s.observe(["a", "b"]).status_code == 200

    with faults.paused("redis"):
        started = time.monotonic()
        try:
            resp = requests.get(s.url("/stm"), timeout=CLIENT_TIMEOUT)
            answered, status = True, resp.status_code
        except requests.exceptions.ReadTimeout:
            answered, status = False, None
        elapsed = time.monotonic() - started

    expect_fixed("P3", answered,
                 f"GET /stm with Redis paused had no answer after {CLIENT_TIMEOUT:.0f} s "
                 "(no Redis socket timeout)")
    expect_fixed("P3", elapsed < 20.0,
                 f"GET /stm with Redis paused took {elapsed:.1f} s (status {status})")
    # Which error it is (404 today, 503 once session reads raise StorageError)
    # is B3's subject; here it only has to be an error, not a hang or a 200.
    assert status is not None and status >= 400, status
