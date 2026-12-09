"""B8: the bloom stage filters, and no stage can empty a prediction by failing.

The bloom stage ran set() on nested event lists and raised; the executor
swallowed it, so the stage never filtered. As the first stage it raised before
doing anything and the prediction came back empty, as did any Python stage
listed first (rapidfuzz). A database stage that failed first did the same.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B8")]


def _setup(live_stack):
    node = new_node("test_b08")
    for tokens in (["a", "b", "c"], ["a", "x", "y"], ["q", "r", "s"]):
        s = live_stack.session(node)
        assert s.observe(tokens).status_code == 200
        assert s.observe(["end"]).status_code == 200
        assert s.learn().status_code == 200
    return node


def _predicted(live_stack, node, config):
    s = live_stack.session(node)
    assert s.set_config(config).status_code == 200
    assert s.observe(["a", "b"]).status_code == 200
    resp = s.predictions()
    assert resp.status_code == 200, resp.text
    return {p["name"] for p in resp.json()["predictions"]}


@pytest.mark.parametrize("pipeline", [["bloom"], ["rapidfuzz"], ["bloom", "rapidfuzz"]],
                         ids=["bloom", "rapidfuzz", "bloom+rapidfuzz"])
def test_a_pipeline_starting_with_a_python_or_bloom_stage_predicts(live_stack, pipeline):
    node = _setup(live_stack)
    baseline = _predicted(live_stack, node, {"filter_pipeline": []})
    assert baseline
    found = _predicted(live_stack, node, {"filter_pipeline": pipeline})
    expect_fixed("B8", found == baseline,
                 f"pipeline {pipeline} predicted {len(found)} pattern(s); the empty pipeline {len(baseline)}")


def test_bloom_after_another_stage_filters_without_failing(live_stack, kato_logs):
    node = _setup(live_stack)
    baseline = _predicted(live_stack, node, {"filter_pipeline": []})
    mark = kato_logs.mark()
    found = _predicted(live_stack, node, {"filter_pipeline": ["jaccard", "bloom"],
                                          "jaccard_threshold": 0.01, "jaccard_min_overlap": 1})
    logs = kato_logs.since(mark)
    expect_fixed("B8", "Filter 'bloom' failed" not in logs,
                 "the bloom stage raised and was skipped: " + next(
                     (line for line in logs.splitlines() if "Filter 'bloom' failed" in line), ""))
    assert found == baseline


def test_bloom_in_character_mode_keeps_every_candidate(live_stack):
    node = _setup(live_stack)
    baseline = _predicted(live_stack, node, {"filter_pipeline": [], "use_token_matching": False})
    found = _predicted(live_stack, node, {"filter_pipeline": ["bloom"], "use_token_matching": False})
    expect_fixed("B8", found == baseline,
                 f"bloom in character mode predicted {len(found)}; the empty pipeline {len(baseline)}")
