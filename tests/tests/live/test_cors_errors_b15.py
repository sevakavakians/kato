"""B15: error responses carry CORS headers, so browsers can read them.

CORSMiddleware was the innermost middleware, so responses produced outside it --
SessionMiddleware's 404 for an unknown session and its rejection of OPTIONS
preflights, and every unhandled 500 -- had no CORS headers (and the 500s no
X-Trace-ID).
"""

import json
import uuid

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B15")]

ORIGIN = {"Origin": "https://app.example"}


def test_unknown_session_404_has_cors_headers(live_stack):
    resp = requests.get(f"{live_stack.base_url}/sessions/session-{uuid.uuid4().hex}/stm",
                        headers=ORIGIN, timeout=10)
    assert resp.status_code == 404
    expect_fixed("B15", resp.headers.get("access-control-allow-origin") == "*",
                 f"404 without CORS headers: {dict(resp.headers)}")


def test_preflight_for_a_session_route_is_answered(live_stack):
    resp = requests.options(f"{live_stack.base_url}/sessions/session-{uuid.uuid4().hex}/observe",
                            headers={**ORIGIN, "Access-Control-Request-Method": "POST",
                                     "Access-Control-Request-Headers": "content-type"}, timeout=10)
    expect_fixed("B15", resp.status_code == 200 and resp.headers.get("access-control-allow-origin") == "*",
                 f"preflight answered {resp.status_code} with headers {dict(resp.headers)}")


def test_unhandled_500_has_cors_and_trace_headers(live_stack):
    s = live_stack.session(new_node("test_b15"))
    # A corrupted record ('time' is not a number) makes observe raise an
    # exception no handler maps: a genuine unhandled 500.
    key = f"kato:session:{s.session_id}"
    r = live_stack.redis()
    record = json.loads(r.get(key))
    record["time"] = "not-a-number"
    r.set(key, json.dumps(record), keepttl=True)

    trace = f"trace-{uuid.uuid4().hex}"
    resp = requests.post(s.url("/observe"), json={"strings": ["x"], "vectors": [], "emotives": {}},
                         headers={**ORIGIN, "X-Trace-ID": trace}, timeout=30)
    assert resp.status_code == 500, resp.text[:200]
    expect_fixed("B15", resp.headers.get("access-control-allow-origin") == "*",
                 f"500 without CORS headers: {dict(resp.headers)}")
    expect_fixed("B15", resp.headers.get("x-trace-id") == trace, "500 without the request's X-Trace-ID")
