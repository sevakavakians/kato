"""B6: the Redis password never appears in logs or API responses.

The live-test stack's KATO connects to Redis as kato_app:livetest-kato, so the
password is known and can be searched for. It was logged at INFO at startup and
returned by the unauthenticated GET /status.
"""

import pytest
import requests
from fixtures.livestack import KATO_CONTAINER, docker, expect_fixed

pytestmark = [pytest.mark.live, pytest.mark.bug("B6")]

PASSWORD = "livetest-kato"


def test_status_does_not_return_the_redis_password(live_stack):
    body = requests.get(f"{live_stack.base_url}/status", timeout=10).json()
    redis_url = body["sessions"].get("redis_url")
    expect_fixed("B6", PASSWORD not in str(body), f"/status returns the Redis password: {redis_url}")
    assert redis_url and "***" in redis_url, redis_url  # still says which server and user


def test_logs_do_not_contain_the_redis_password(live_stack):
    result = docker("logs", KATO_CONTAINER, check=False)
    logs = result.stdout + result.stderr
    leaks = [line for line in logs.splitlines() if PASSWORD in line]
    expect_fixed("B6", not leaks, f"{len(leaks)} log line(s) contain the Redis password, e.g. {leaks[:1]}")
