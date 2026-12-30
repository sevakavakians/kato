"""Backlog item 126 (DECISION-106): a learn whose vector Qdrant cannot store is a 503.

With Qdrant down, a learn holding a vector answered 200 "learned" and the
vector never reached Qdrant: it stayed staged until its TTL, and unless a later
learn named it, the pattern kept a VCTR| symbol with nothing behind it. The
learn now answers 503 STORAGE_ERROR (qdrant) before anything is written; the
session keeps its STM and the vector stays staged, so the retry stores it.
"""

import pytest
from fixtures.livestack import expect_fixed, kb_id_for, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("QVEC-126")]

VECTOR = [0.11, 0.22, 0.33, 0.44]


def _points(live_stack, node: str) -> int | str:
    info = live_stack.qdrant("GET", f"/collections/vectors_{kb_id_for(node)}")
    return info.json()["result"]["points_count"] if info.status_code == 200 else f"no collection ({info.status_code})"


def _storage_error(resp) -> str:
    if resp.status_code != 503:
        return f"{resp.status_code} {resp.text[:200]}"
    err = resp.json().get("error", {})
    return f"503 {err.get('code')} {err.get('context', {}).get('storage_type')}"


def test_a_learn_with_qdrant_down_is_a_503_and_the_retry_stores_the_vector(live_stack, faults):
    node = new_node("test_qvec126")
    s = live_stack.session(node)
    # The vector is observed before the outage: an observe with a vector is itself
    # a 503 while Qdrant is down (test_observe_qdrant_outage.py).
    observed = [s.observe(["v"], vectors=[VECTOR]).status_code, s.observe(["w"]).status_code]
    with faults.stopped("qdrant"):
        learned = s.learn()
    answered = _storage_error(learned)
    after = _points(live_stack, node)
    expect_fixed("QVEC-126", answered == "503 STORAGE_ERROR qdrant",
                 f"with Qdrant down the learn answered {answered} (observes {observed}); after Qdrant "
                 f"came back the node's collection held {after} point(s)")

    stm = s.stm().json()["stm"]
    assert len(stm) == 2, f"the refused learn must leave the STM for the retry: {stm}"
    retried = s.learn()
    assert retried.status_code == 200, retried.text[:300]
    name = retried.json()["pattern_name"].removeprefix("PTRN|")
    assert _points(live_stack, node) == 1, "the retry stores the staged vector"
    assert live_stack.frequency(kb_id_for(node), name) == 1, "the refused learn counted nothing"


def test_an_auto_learn_with_qdrant_down_is_a_503_and_the_retry_stores_the_vector(live_stack, faults):
    node = new_node("test_qvec126")
    s = live_stack.session(node, config={"max_pattern_length": 2})
    first = s.observe(["v"], vectors=[VECTOR]).status_code
    with faults.stopped("qdrant"):
        triggering = s.observe(["w"])
    answered = _storage_error(triggering)
    expect_fixed("QVEC-126", answered == "503 STORAGE_ERROR qdrant",
                 f"with Qdrant down the observe that auto-learns answered {answered} (first observe "
                 f"{first}); the node's collection then held {_points(live_stack, node)} point(s)")

    retried = s.observe(["w"])
    assert retried.status_code == 200 and retried.json().get("auto_learned_pattern"), retried.text[:300]
    assert _points(live_stack, node) == 1, "the retried auto-learn stores the staged vector"
