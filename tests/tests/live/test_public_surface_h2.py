"""Wave H2 (DECISION-068): stub routes removed; the routes that carry the data stay.

The root GET /percept-data and GET /cognition-data returned hard-coded empty
data: the per-node state they once read was shared by every session on the
node, so after the stateless refactor they could not know which session to
answer for. The same data comes per session from GET /sessions/{id}/percept-data
and /sessions/{id}/cognition-data. GET /sessions/test/{id} was a routing test the
session middleware made unreachable. All three are removed in 9.0.0.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("H2-ROUTES")]

REMOVED = ["/percept-data", "/cognition-data", "/sessions/test/{test_id}"]


def test_the_stub_routes_are_gone(live_stack):
    base = live_stack.base_url
    node = new_node("test_h2_routes")
    for path in ("/percept-data", "/cognition-data"):
        resp = requests.get(f"{base}{path}", params={"node_id": node}, timeout=30)
        expect_fixed("H2-ROUTES", resp.status_code == 404,
                      f"GET {path} answered {resp.status_code}: {resp.text[:200]}")
    paths = requests.get(f"{base}/openapi.json", timeout=30).json()["paths"]
    present = [p for p in REMOVED if p in paths]
    expect_fixed("H2-ROUTES", not present, f"still in the OpenAPI document: {present}")


def test_the_session_routes_still_carry_percept_and_cognition_data(live_stack):
    session = live_stack.session(new_node("test_h2_routes"))
    assert session.observe(["b", "a"], emotives={"utility": 0.5}).status_code == 200
    assert session.observe(["c"]).status_code == 200

    percept = requests.get(session.url("/percept-data"), timeout=30)
    assert percept.status_code == 200, percept.text
    assert percept.json()["percept_data"]["strings"] == ["c"]

    cognition = requests.get(session.url("/cognition-data"), timeout=30)
    assert cognition.status_code == 200, cognition.text
    assert cognition.json()["cognition_data"]["short_term_memory"] == [["a", "b"], ["c"]]
