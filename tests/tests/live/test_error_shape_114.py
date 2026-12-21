"""Backlog item 114 (DECISION-092): every error has one body.

Errors came in five shapes: a `detail` string, a `detail` object, a `detail`
list (422), the session middleware's `{"error": {..., "session_id"}}` and KATO's
own envelope, so an unknown session alone had two. Every error now answers

    {"error": {"code": <string>, "message": <string>, "context": <object>}}

with KATO's errors adding `type`, `recoverable`, `timestamp` and, when they
have them, `recovery_suggestions`.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("ERR-114")]

SESSION_RECORDS = "kato:session:"
UNKNOWN = "session-unknown-114"


def _error(resp, status: int, code: str) -> dict:
    """The response's error object, after checking it has the one shape."""
    try:
        body = resp.json()
    except ValueError:
        body = resp.text[:200]
    err = body.get("error") if isinstance(body, dict) else None
    shaped = (resp.status_code == status and isinstance(body, dict) and set(body) == {"error"}
              and isinstance(err, dict) and err.get("code") == code
              and isinstance(err.get("message"), str) and isinstance(err.get("context"), dict))
    expect_fixed("ERR-114", shaped,
                 f"expected {status} {{'error': {{'code': {code!r}, 'message', 'context'}}}}, "
                 f"got {resp.status_code} {str(body)[:300]}")
    return err


@pytest.fixture
def session(live_stack):
    return live_stack.session(new_node("test_err114"))


def _url(live_stack, path: str) -> str:
    return f"{live_stack.base_url}{path}"


@pytest.mark.parametrize("method, path", [
    ("GET", f"/sessions/{UNKNOWN}"),
    ("DELETE", f"/sessions/{UNKNOWN}"),
    ("POST", f"/sessions/{UNKNOWN}/observe"),
    ("POST", f"/sessions/{UNKNOWN}/learn"),
    ("GET", f"/sessions/{UNKNOWN}/predictions"),
])
def test_an_unknown_session_is_one_error_everywhere(live_stack, method, path):
    body = {"strings": ["a"], "vectors": [], "emotives": {}} if path.endswith("/observe") else None
    resp = requests.request(method, _url(live_stack, path), json=body, timeout=30)
    err = _error(resp, 404, "SESSION_NOT_FOUND")
    assert err["context"].get("session_id") == UNKNOWN, err


def test_learning_an_empty_stm(session):
    err = _error(session.learn(), 400, "BAD_REQUEST")
    assert err["message"] == "Cannot learn from empty STM", err


def test_a_config_value_out_of_range(session):
    err = _error(session.set_config({"recall_threshold": 7}), 400, "INVALID_CONFIGURATION")
    assert "recall_threshold" in err["context"].get("validation_errors", {}), err


def test_a_session_created_with_a_refused_key(live_stack):
    resp = requests.post(_url(live_stack, "/sessions"), timeout=30,
                         json={"node_id": new_node("test_err114"), "config": {"sort_symbols": False}})
    err = _error(resp, 400, "INVALID_CONFIGURATION")
    assert "sort_symbols" in err["context"].get("validation_errors", {}), err


def test_a_vector_of_another_dimension(session):
    assert session.observe(["v"], vectors=[[0.1, 0.2, 0.3, 0.4]]).status_code == 200
    assert session.observe(["w"]).status_code == 200
    assert session.learn().status_code == 200
    err = _error(session.observe(["v"], vectors=[[0.1, 0.2]]), 400, "VECTOR_DIMENSION_ERROR")
    assert (err["context"].get("expected_dimension"), err["context"].get("actual_dimension")) == (4, 2), err
    assert not err["message"].startswith("VECTOR_DIMENSION_ERROR:"), err["message"]


@pytest.mark.parametrize("method, path, kwargs, loc", [
    ("POST", "/observe", {"json": {"strings": "not-a-list"}}, ["body", "strings"]),
    ("POST", "/extend", {"params": {"ttl_seconds": -5}}, ["query", "ttl_seconds"]),
])
def test_a_request_that_fails_validation(live_stack, session, method, path, kwargs, loc):
    resp = requests.request(method, session.url(path), timeout=30, **kwargs)
    err = _error(resp, 422, "VALIDATION_ERROR")
    found = err["context"].get("validation_errors", [])
    assert [e.get("loc") for e in found] == [loc], found
    assert found[0].get("field") == ".".join(loc) and found[0].get("message"), found


@pytest.mark.parametrize("method, path, status, code", [
    ("GET", "/no/such/path", 404, "NOT_FOUND"),
    ("DELETE", "/health", 405, "METHOD_NOT_ALLOWED"),
    ("GET", "/metrics/no_such_metric", 404, "NOT_FOUND"),
])
def test_http_errors(live_stack, method, path, status, code):
    _error(requests.request(method, _url(live_stack, path), timeout=30), status, code)


def test_an_unknown_pattern(live_stack, session):
    resp = requests.get(_url(live_stack, "/pattern/" + "0" * 40), params={"node_id": session.node_id}, timeout=30)
    _error(resp, 404, "NOT_FOUND")


def test_a_kato_error_keeps_its_extra_members(session, faults):
    """A KATO error already had the one shape; it keeps type, recoverable, timestamp."""
    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = session.observe(["a"])
    err = _error(resp, 503, "STORAGE_ERROR")
    assert err["recoverable"] is True and err["type"] == "StorageError" and "timestamp" in err, err
    assert err["recovery_suggestions"]["retry_recommended"] is True, err
