"""Backlog item 102 (DECISION-090): a full Redis is a 503, and /health says so.

In-process checks of the parts the live test (tests/tests/live/test_redis_full_102.py)
exercises on the stack: the handlers find a Redis OOM refusal however it was
wrapped, and the monitor's Redis memory sample becomes /health issues.
"""

import json

import pytest
from redis.exceptions import OutOfMemoryError
from starlette.requests import Request

from kato.exceptions import DataConsistencyError, ObservationError, StorageError
from kato.exceptions.handlers import generic_exception_handler, kato_v2_exception_handler, redis_refusal
from kato.monitoring import redis_memory
from kato.monitoring.reports import health_from

OOM = "command not allowed when used memory > 'maxmemory'."


def _request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/sessions/s/observe",
                    "headers": [], "query_string": b"", "state": {}})


def _wrapped_in_observation_error() -> ObservationError:
    try:
        try:
            raise OutOfMemoryError(OOM)
        except Exception as e:
            raise ObservationError(f"Failed to process observation: {e}") from None
    except ObservationError as wrapped:
        # `from None` hides the cause from tracebacks but keeps __context__.
        return wrapped


def _reraised_as_plain_exception() -> Exception:
    try:
        try:
            raise OutOfMemoryError(OOM)
        except Exception as e:
            raise Exception(f"Exception in learnPattern: {e}")  # noqa: TRY002 (the code under test does this)
    except Exception as plain:
        return plain


def test_redis_refusal_finds_the_oom_directly_and_through_wrappers():
    for exc in (OutOfMemoryError(OOM), _wrapped_in_observation_error(), _reraised_as_plain_exception()):
        refusal = redis_refusal(exc)
        assert isinstance(refusal, StorageError), exc
        assert refusal.context["storage_type"] == "redis"
        assert "maxmemory" in refusal.message
        assert refusal.recoverable is True


def test_redis_refusal_ignores_other_errors():
    assert redis_refusal(ValueError("no")) is None
    looped = RuntimeError("a")
    looped.__context__ = RuntimeError("b")
    looped.__context__.__context__ = looped
    assert redis_refusal(looped) is None


async def test_a_wrapped_refusal_answers_503_storage_error():
    resp = await kato_v2_exception_handler(_request(), _wrapped_in_observation_error())
    body = json.loads(resp.body)
    assert resp.status_code == 503
    assert body["error"]["code"] == "STORAGE_ERROR"
    assert body["error"]["recovery_suggestions"]["retry_recommended"] is True


async def test_a_raw_refusal_answers_503_storage_error():
    resp = await generic_exception_handler(_request(), OutOfMemoryError(OOM))
    assert resp.status_code == 503
    assert json.loads(resp.body)["error"]["code"] == "STORAGE_ERROR"


async def test_other_unexpected_errors_stay_500():
    resp = await generic_exception_handler(_request(), ValueError("boom"))
    assert resp.status_code == 500
    assert json.loads(resp.body)["error"]["code"] == "INTERNAL_ERROR"


async def test_a_typed_error_keeps_its_own_status():
    """Part of the request was stored: a retry is not safe, so no 503."""
    try:
        try:
            raise OutOfMemoryError(OOM)
        except Exception:
            raise DataConsistencyError("s", "auto-learned, then could not save the session") from None
    except DataConsistencyError as typed:
        resp = await kato_v2_exception_handler(_request(), typed)
    assert resp.status_code == 500
    assert json.loads(resp.body)["error"]["code"] == "DATA_CONSISTENCY_ERROR"


def _sample(used: int, maximum: int, policy: str = "noeviction") -> dict:
    return redis_memory.parse_info({"used_memory": used, "maxmemory": maximum, "maxmemory_policy": policy})


def test_parse_info():
    assert _sample(450, 1000) == {"used_bytes": 450, "max_bytes": 1000, "percent": 45.0, "policy": "noeviction"}
    assert _sample(450, 0)["percent"] is None


@pytest.mark.parametrize("sample, expected", [
    (None, []),
    (_sample(899, 1000), []),
    (_sample(900, 1000), ["Redis memory at 90% of maxmemory"]),
    (_sample(100, 1000, "allkeys-lru"), ["Redis maxmemory-policy allkeys-lru evicts keys"]),
    (_sample(950, 1000, "volatile-lru"), ["Redis memory at 95%", "Redis maxmemory-policy volatile-lru evicts"]),
    (_sample(10**9, 0, "allkeys-lru"), []),  # no limit: nothing is evicted, nothing to report
])
def test_issues(sample, expected):
    found = redis_memory.issues(sample)
    assert len(found) == len(expected)
    for issue, start in zip(found, expected, strict=True):
        assert issue.startswith(start), issue


def test_health_from_degrades_on_a_redis_issue_and_never_improves_unhealthy():
    ok = {"cpu_percent": 10.0, "memory_percent": 10.0}
    assert health_from(ok, 0.0, _sample(100, 1000))["status"] == "healthy"
    near = health_from(ok, 0.0, _sample(950, 1000))
    assert near["status"] == "degraded"
    assert near["metrics"]["redis_memory_percent"] == 95.0
    worse = health_from({"cpu_percent": 10.0, "memory_percent": 95.0}, 0.0, _sample(950, 1000))
    assert worse["status"] == "unhealthy"
    assert health_from(ok, 0.0)["issues"] == []
