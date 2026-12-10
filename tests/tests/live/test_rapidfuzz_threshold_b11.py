"""B11: the rapidfuzz stage uses the recall threshold the scorer uses.

It read the session's raw recall_threshold, which is None unless the session
set it, and fell back to 0.1. On a node whose default (RECALL_THRESHOLD) is
lower, it dropped patterns the scorer keeps.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B11")]


def _predicted(base_url, node, pipeline):
    sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
    url = f"{base_url}/sessions/{sid}"
    assert requests.post(f"{url}/config", json={"config": {
        "filter_pipeline": pipeline, "jaccard_threshold": 0.01, "jaccard_min_overlap": 1}},
        timeout=30).status_code == 200
    assert requests.post(f"{url}/observe", json={"strings": ["a", "b"], "vectors": [], "emotives": {}},
                         timeout=30).status_code == 200
    return {p["name"] for p in requests.get(f"{url}/predictions", timeout=60).json()["predictions"]}


def test_rapidfuzz_keeps_what_the_scorer_keeps_at_the_node_default(live_stack):
    with kato_variant("b11-recall05", RECALL_THRESHOLD="0.05") as base_url:
        node = new_node("test_b11")
        sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
        url = f"{base_url}/sessions/{sid}"
        # One event: a, b and 53 others. Against the STM [a, b] its similarity
        # is 2*2/(2+55) = 0.070: above the node default 0.05, below 0.1.
        event = ["a", "b"] + [f"z{i:02d}" for i in range(53)]
        assert requests.post(f"{url}/observe", json={"strings": event, "vectors": [], "emotives": {}},
                             timeout=30).status_code == 200
        name = requests.post(f"{url}/learn", timeout=30).json()["pattern_name"].removeprefix("PTRN|")

        baseline = _predicted(base_url, node, [])
        assert name in baseline, "the scorer keeps the pattern at the node's 0.05 threshold"
        piped = _predicted(base_url, node, ["jaccard", "rapidfuzz"])
        expect_fixed("B11", name in piped,
                     "the rapidfuzz stage dropped a pattern the scorer keeps (it used 0.1, not 0.05)")
