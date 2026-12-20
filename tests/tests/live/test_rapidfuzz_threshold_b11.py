"""B11: the rapidfuzz stage uses the recall threshold the scorer uses.

It read the session's raw recall_threshold and fell back to 0.1 where the
scorer used another value, so it dropped patterns the scorer keeps. A session
that sets recall_threshold below 0.1 has both use its value.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B11")]


def _predicted(live_stack, node, pipeline):
    session = live_stack.session(node, config={"recall_threshold": 0.05})
    assert session.set_config({"filter_pipeline": pipeline, "jaccard_threshold": 0.01,
                               "jaccard_min_overlap": 1}).status_code == 200
    assert session.observe(["a", "b"]).status_code == 200
    return {p["name"] for p in session.predictions().json()["predictions"]}


def test_rapidfuzz_keeps_what_the_scorer_keeps_at_the_session_threshold(live_stack):
    node = new_node("test_b11")
    learner = live_stack.session(node)
    # One event: a, b and 53 others. Against the STM [a, b] its similarity
    # is 2*2/(2+55) = 0.070: above the session's 0.05, below the default 0.1.
    event = ["a", "b"] + [f"z{i:02d}" for i in range(53)]
    assert learner.observe(event).status_code == 200
    name = learner.learn().json()["pattern_name"].removeprefix("PTRN|")

    baseline = _predicted(live_stack, node, [])
    assert name in baseline, "the scorer keeps the pattern at the session's 0.05 threshold"
    piped = _predicted(live_stack, node, ["jaccard", "rapidfuzz"])
    expect_fixed("B11", name in piped,
                 "the rapidfuzz stage dropped a pattern the scorer keeps (it used 0.1, not 0.05)")
