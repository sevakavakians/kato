"""Backlog item 116 (DECISION-103): a session sets its own `potential` weights.

`potential`, the default ranking key, adds eleven terms, each times a weight
fitted once offline. A session's `potential_weights` (eleven finite numbers, in
the order of the terms) replaces them for its own predictions; unset, the
fitted weights apply. Anything else is a 400 naming the key.
"""

import math

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("POTW-116")]

TERMS = ('snr', 'fragmentation', 'inverse_fragmentation', 'last_event_matched', 'last_event_share',
         'recency_07', 'recency_09', 'tversky', 'cosine_idf_present', 'evidence_to_end', 'log_frequency')
FITTED = [0.5843639561444975, -0.7701727284444962, 0.3874235103814889, 2.7551983021381603,
          0.022364665110185304, 1.7897143000355997, 0.0632088710855439, 0.947709643038957,
          6.037962738972206, 2.2050945031820732, 0.6797831284041117]


def _node_with_patterns(live_stack) -> str:
    """A node holding `a b c` once and `a x y` three times."""
    node = new_node("test_potw116")
    s = live_stack.session(node)
    for events, times in (((["a"], ["b"], ["c"]), 1), ((["a"], ["x"], ["y"]), 3)):
        for _ in range(times):
            for event in events:
                assert s.observe(event).status_code == 200
            assert s.learn().status_code == 200
    s.delete()
    return node


def _predict(live_stack, node: str, config: dict | None = None) -> tuple[int, list]:
    """Create a session (with `config`), observe `a` then `b`; (config status, predictions)."""
    s = live_stack.session(node)
    status = s.set_config(config).status_code if config else 200
    for event in (["a"], ["b"]):
        s.observe(event)
    resp = s.predictions()
    predictions = resp.json().get("predictions", []) if resp.status_code == 200 else []
    s.delete()
    return status, predictions


def _potentials(predictions) -> dict:
    return {p["name"]: p["potential"] for p in predictions}


def test_doubled_weights_double_every_potential(live_stack):
    node = _node_with_patterns(live_stack)
    _, fitted = _predict(live_stack, node)
    status, doubled = _predict(live_stack, node, {"potential_weights": [2.0 * w for w in FITTED]})
    assert len(fitted) == 2, fitted
    expect_fixed("POTW-116", status == 200 and _potentials(doubled) == {n: 2.0 * v for n, v in _potentials(fitted).items()},
                 f"with every weight doubled (config answered {status}) the potentials were "
                 f"{_potentials(doubled)}, the fitted ones {_potentials(fitted)}")


def test_weights_change_the_ranking(live_stack):
    node = _node_with_patterns(live_stack)
    _, fitted = _predict(live_stack, node)
    assert fitted[0]["future"] == [["c"]], "with the fitted weights the exact match `a b c` ranks first"

    only_frequency = [0.0] * len(TERMS)
    only_frequency[TERMS.index("log_frequency")] = 1.0
    status, weighted = _predict(live_stack, node, {"potential_weights": only_frequency})
    by_frequency = {p["frequency"]: p["potential"] for p in weighted}
    expect_fixed("POTW-116", status == 200 and weighted[0]["future"] == [["x"], ["y"]]
                 and by_frequency == {1: 0.0, 3: math.log(3)},
                 f"with only log_frequency weighted (config answered {status}) the top prediction's "
                 f"future was {weighted[0]['future'] if weighted else None} and the potentials by "
                 f"frequency {by_frequency}; ranked by frequency alone, `a x y` (3 learns) comes first")


def test_a_session_without_weights_uses_the_fitted_ones(live_stack):
    node = _node_with_patterns(live_stack)
    _, fitted = _predict(live_stack, node)
    status, explicit = _predict(live_stack, node, {"potential_weights": FITTED})
    expect_fixed("POTW-116", status == 200, f"a session config setting potential_weights answered {status}")
    assert _potentials(explicit) == _potentials(fitted)


@pytest.mark.parametrize("weights", [[1.0] * 10, [1.0] * 10 + ["x"], [1.0] * 10 + [True], "snr"])
def test_anything_but_eleven_finite_numbers_is_a_400_naming_the_key(live_stack, weights):
    created = live_stack.http.post(f"{live_stack.base_url}/sessions", timeout=30, json={
        "node_id": new_node("test_potw116"), "config": {"potential_weights": weights}})
    s = live_stack.session(new_node("test_potw116"))
    updated = s.set_config({"potential_weights": weights})
    s.delete()
    for what, resp in (("create", created), ("update", updated)):
        body = resp.json()
        errors = body.get("error", {}).get("context", {}).get("validation_errors", {}) if resp.status_code == 400 else {}
        refused = [e for e in errors if e.get("field") == "potential_weights"] if isinstance(errors, list) \
            else ([errors["potential_weights"]] if "potential_weights" in errors else [])
        expect_fixed("POTW-116", resp.status_code == 400 and "11 finite numbers" in str(refused),
                     f"session {what} with potential_weights={weights!r} answered {resp.status_code} {body}")


def _config(live_stack, s) -> dict:
    return live_stack.http.get(s.url("/config"), timeout=30).json()["config"]


def test_the_session_config_shows_the_weights(live_stack):
    s = live_stack.session(new_node("test_potw116"))
    try:
        shown = _config(live_stack, s).get("potential_weights")
        expect_fixed("POTW-116", shown == FITTED,
                     f"GET config of a session without weights shows potential_weights={shown!r}")
        own = [0.5] * len(TERMS)
        assert s.set_config({"potential_weights": own}).status_code == 200
        assert _config(live_stack, s)["potential_weights"] == own
    finally:
        s.delete()
