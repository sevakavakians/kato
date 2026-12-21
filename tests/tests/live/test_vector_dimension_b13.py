"""B13: a vector of the wrong dimension is rejected with 400 at observe.

Nothing checked dimensions at observe. A vector of another dimension was
observed with no neighbour symbols and then failed to index on every learn;
vectors of different dimensions in one observation failed on numpy
broadcasting with a 500. The documented answer is a 400 naming both
dimensions, which the endpoints have but never reached.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B13")]


def _vec(dim: int, seed: int) -> list[float]:
    return [((i * 31 + seed * 17) % 97) / 97.0 for i in range(dim)]


def _staged(live_stack, kb_id) -> int:
    return len(list(live_stack.redis().scan_iter(match=f"{kb_id}:vector_staging:*", count=1000)))


def test_a_vector_of_another_dimension_is_rejected(live_stack):
    s = live_stack.session(new_node("test_b13"))
    assert s.observe(["v1"], vectors=[_vec(768, 1)]).status_code == 200
    assert s.observe(["v2"]).status_code == 200
    assert s.learn().status_code == 200  # creates the node's 768-dimension collection
    staged_before = _staged(live_stack, s.kb_id)

    resp = s.observe(["v3"], vectors=[_vec(512, 2)])
    expect_fixed("B13", resp.status_code == 400,
                 f"a 512-dimension vector on a 768-dimension node answered {resp.status_code}")
    detail = resp.json().get("error", {}).get("context", {})
    assert detail.get("expected_dimension") == 768 and detail.get("actual_dimension") == 512, detail
    assert _staged(live_stack, s.kb_id) == staged_before, "the rejected vector was staged"


def test_vectors_of_different_dimensions_in_one_observation_are_a_400(live_stack):
    s = live_stack.session(new_node("test_b13"))
    resp = s.observe(["m"], vectors=[_vec(768, 3), _vec(512, 4)])
    expect_fixed("B13", resp.status_code == 400,
                 f"mixed 768/512 vectors answered {resp.status_code}: {resp.text[:200]}")
