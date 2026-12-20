"""B12: a node's sort_symbols decides how the events of its sessions are ordered.

The setting was stored per session but never read: the processor, shared by
every session of a node, sorted with the node's default. Event order is part of
a pattern's name, so it is a node value (POST /sessions/{id}/node-config): every
session of a node orders its events the same way, and a session cannot set it.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B12")]


def _stored_pattern_events(live_stack, kb_id, name):
    import json

    out = live_stack.ch(
        "SELECT pattern_data FROM kato.patterns_data WHERE kb_id = {kb:String} AND name = {name:String} "
        "LIMIT 1 FORMAT JSONEachRow", {"kb": kb_id, "name": name})
    return json.loads(out)["pattern_data"]


def test_nodes_order_events_as_each_is_configured(live_stack):
    sorting = live_stack.session(new_node("test_b12"))
    unsorted = live_stack.session(new_node("test_b12"))
    assert unsorted.set_node_config({"sort_symbols": False}).status_code == 200

    events = [["b", "a"], ["z", "y", "x"], ["m", "k"]]
    for event in events:
        assert sorting.observe(event).status_code == 200
        assert unsorted.observe(event).status_code == 200

    assert live_stack.session_record(sorting.session_id)["stm"] == [sorted(e) for e in events]
    stm = live_stack.session_record(unsorted.session_id)["stm"]
    expect_fixed("B12", stm == events, f"a node with sort_symbols=false stored {stm}")

    name = unsorted.learn().json()["pattern_name"].removeprefix("PTRN|")
    live_stack.flush_async_inserts()
    expect_fixed("B12", _stored_pattern_events(live_stack, unsorted.kb_id, name) == events,
                 "the learned pattern's events were sorted")


def test_every_session_of_a_node_uses_the_nodes_order(live_stack):
    node = new_node("test_b12")
    first, second = live_stack.session(node), live_stack.session(node)
    assert first.set_node_config({"sort_symbols": False}).status_code == 200
    for session in (first, second):
        assert session.observe(["chunk two", "chunk one"]).status_code == 200
        stm = live_stack.session_record(session.session_id)["stm"]
        expect_fixed("B12", stm == [["chunk two", "chunk one"]],
                     f"a session of a node with sort_symbols=false stored {stm}")


def test_use_token_matching_does_not_change_the_order(live_stack):
    s = live_stack.session(new_node("test_b12"))
    assert s.set_config({"use_token_matching": False}).status_code == 200
    assert s.observe(["chunk two", "chunk one"]).status_code == 200
    assert live_stack.session_record(s.session_id)["stm"] == [["chunk one", "chunk two"]]
