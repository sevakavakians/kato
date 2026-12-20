"""B10: a vector's name identifies exactly that vector.

VCTR| names were the SHA1 of str(array). numpy prints 8 significant digits and
abbreviates arrays over 1000 values with '...', so distinct vectors shared a
name -- and one Qdrant point -- while the int and float copies of one vector
got different names.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B10")]


def _vctr_name(live_stack, node, vector) -> str:
    """Observe `vector` in its own session of a self_only node (the event holds
    just its own name) and return that name."""
    s = live_stack.session(node)
    assert s.set_node_config({"vector_event_mode": "self_only"}).status_code == 200
    resp = s.observe(["v"], vectors=[vector])
    assert resp.status_code == 200, resp.text
    return next(sym for event in live_stack.session_record(s.session_id)["stm"] for sym in event
                if sym.startswith("VCTR|"))


def test_long_vectors_differing_in_one_value_get_different_names(live_stack):
    node = new_node("test_b10")
    a = [0.0] * 1536
    b = list(a)
    b[700] = 1.0
    expect_fixed("B10", _vctr_name(live_stack, node, a) != _vctr_name(live_stack, node, b),
                 "two 1536-value vectors that differ at index 700 got the same name")


def test_vectors_differing_past_eight_digits_get_different_names(live_stack):
    node = new_node("test_b10")
    a = [0.1, 0.2, 0.3, 0.4]
    b = [0.1 + 1e-10, 0.2, 0.3, 0.4]
    expect_fixed("B10", _vctr_name(live_stack, node, a) != _vctr_name(live_stack, node, b),
                 "vectors that differ by 1e-10 got the same name")


def test_the_same_values_get_the_same_name_as_int_or_float(live_stack):
    node = new_node("test_b10")
    expect_fixed("B10", _vctr_name(live_stack, node, [1, 0, 0, 2]) == _vctr_name(live_stack, node, [1.0, 0.0, 0.0, 2.0]),
                 "the int and float forms of one vector got different names")


def test_distinct_vectors_are_stored_as_distinct_points(live_stack):
    node = new_node("test_b10")
    collection = None
    for value in (0.0, 1.0):
        s = live_stack.session(node)
        assert s.set_node_config({"vector_event_mode": "self_only"}).status_code == 200
        vector = [0.5] * 1536
        vector[1000] = value
        assert s.observe(["v"], vectors=[vector]).status_code == 200
        assert s.observe(["w"]).status_code == 200
        assert s.learn().status_code == 200
        collection = f"vectors_{s.kb_id}"
    points = live_stack.qdrant("GET", f"/collections/{collection}").json()["result"]["points_count"]
    expect_fixed("B10", points == 2, f"two distinct vectors were stored as {points} point(s)")
