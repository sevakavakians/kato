"""Wave H2 (DECISION-068): GET /sessions/{id}/predictions?unique_id= returns an observation's stored predictions.

Every observe that predicts stores its predictions under the observation's
unique_id (returned in the observe response) for the session's TTL, and the
API reference documents reading them back with ?unique_id=. The endpoint
ignored the parameter and always answered with the session's current
predictions, so the stored ones could never be read.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("H2-UNIQUEID")]


def _names(body):
    return [p["name"] for p in body["predictions"]]


def test_an_observation_s_stored_predictions_can_be_read_back(live_stack):
    session = live_stack.session(new_node("test_h2_uid"))
    for sequence in ([["alpha", "beta"], ["gamma"]], [["omega", "psi"], ["chi"]]):
        for event in sequence:
            assert session.observe(event).status_code == 200
        assert session.learn().status_code == 200

    first = session.observe(["alpha"])
    assert first.status_code == 200, first.text
    uid_first = first.json()["unique_id"]
    at_first = session.predictions().json()
    assert _names(at_first), "setup: observing 'alpha' should predict the first pattern"

    assert session.observe(["omega"]).status_code == 200
    now = session.predictions().json()
    assert _names(now) != _names(at_first), "setup: the second observation should predict differently"

    stored = live_stack.http.get(session.url("/predictions"), params={"unique_id": uid_first}, timeout=30)
    expect_fixed("H2-UNIQUEID", stored.status_code == 200 and _names(stored.json()) == _names(at_first),
                 f"?unique_id= returned {stored.status_code} {_names(stored.json()) if stored.ok else stored.text[:200]}, "
                 f"expected the first observation's {_names(at_first)} (current: {_names(now)})")
    assert stored.json()["unique_id"] == uid_first


def test_an_unknown_unique_id_is_not_found(live_stack):
    session = live_stack.session(new_node("test_h2_uid"))
    assert session.observe(["anything"]).status_code == 200
    resp = live_stack.http.get(session.url("/predictions"), params={"unique_id": "obs-" + "0" * 32}, timeout=30)
    expect_fixed("H2-UNIQUEID", resp.status_code == 404,
                 f"an unknown unique_id answered {resp.status_code}: {resp.text[:200]}")
