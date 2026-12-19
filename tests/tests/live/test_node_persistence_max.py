"""Persistence is a node maximum; a session's `persistence` is a read window.

Owner design (replaces backlog item 96, DECISION-071, under which a session's
`persistence` trimmed the pattern's stored window for every reader):

- The node's maximum is how many emotive entries each of its patterns keeps.
  Every learn, on every path, trims the stored window to it, whatever the
  learning session sets. It is the node's own value when it has set one
  (POST /sessions/{id}/node-config) and the server's PERSISTENCE otherwise.
- A session's `persistence` limits how many of the newest entries its
  predictions average: min(session persistence, node maximum). A value at or
  above the maximum reads the maximum.
- The maximum can be raised or lowered at any time without clearing the node.
  Reads follow it at once; each later learn of a pattern trims to it; stored
  windows are not rewritten when it changes.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("PERS-NODE")]


def _entries(values) -> list[dict]:
    return [{"k": float(v)} for v in values]


def _window(stack, node: str, pattern: str) -> list[dict]:
    resp = stack.http.get(f"{stack.base_url}/pattern/{pattern.removeprefix('PTRN|')}",
                          params={"node_id": node}, timeout=30)
    assert resp.status_code == 200, resp.text
    return resp.json()["pattern"]["pattern"]["emotives"]


def _config(session) -> dict:
    resp = session.stack.http.get(session.url("/config"), timeout=30)
    assert resp.status_code == 200, resp.text
    return resp.json()["config"]


def _node_config(session) -> dict:
    resp = session.stack.http.get(session.url("/node-config"), timeout=30)
    expect_fixed("PERS-NODE", resp.status_code == 200,
                 f"GET node-config answered {resp.status_code}: {resp.text[:200]}")
    return resp.json()


def _set_node_max(session, value) -> dict:
    resp = session.stack.http.post(session.url("/node-config"),
                                   json={"max_persistence": value}, timeout=30)
    expect_fixed("PERS-NODE", resp.status_code == 200,
                 f"POST node-config answered {resp.status_code}: {resp.text[:200]}")
    return resp.json()


def _learn(session, prefix: str, values) -> str:
    """Observe one event per value, each carrying emotive k=value, then learn."""
    for i, value in enumerate(values):
        resp = session.observe([f"{prefix}{i}"], emotives={"k": float(value)})
        assert resp.status_code == 200, resp.text
    resp = session.learn()
    assert resp.status_code == 200, resp.text
    return resp.json()["pattern_name"]


def _predicted_k(session, pattern: str, prefix: str = "p") -> float:
    assert session.stack.http.post(session.url("/clear-stm"), timeout=30).status_code == 200
    for symbol in (f"{prefix}0", f"{prefix}1"):
        assert session.observe([symbol]).status_code == 200
    resp = session.predictions()
    assert resp.status_code == 200, resp.text
    emotives = {p["name"].removeprefix("PTRN|"): p["emotives"] for p in resp.json()["predictions"]}
    name = pattern.removeprefix("PTRN|")
    assert name in emotives, f"{pattern} not predicted: {list(emotives)}"
    return emotives[name]["k"]


@pytest.fixture
def server_persistence(live_stack) -> int:
    """The server's PERSISTENCE, as a session without its own value resolves it."""
    return _config(live_stack.session(new_node("test_persnode")))["persistence"]


def test_node_config_reports_the_server_value_until_set(live_stack, server_persistence):
    session = live_stack.session(new_node("test_persnode"))
    config = _node_config(session)
    assert config == {**config, "max_persistence": server_persistence, "source": "server"}


@pytest.mark.parametrize("persistence", [2, 8])
def test_a_session_value_does_not_trim_the_stored_window(live_stack, server_persistence, persistence):
    assert persistence != server_persistence
    node = new_node("test_persnode")
    pattern = _learn(live_stack.session(node, config={"persistence": persistence}), "p", range(10))
    window = _window(live_stack, node, pattern)
    expect_fixed("PERS-NODE", window == _entries(range(10))[-server_persistence:],
                 f"a session with persistence {persistence} stored {len(window)} entries "
                 f"(expected the node maximum, {server_persistence})")


def test_a_learn_keeps_the_nodes_own_maximum(live_stack):
    node = new_node("test_persnode")
    session = live_stack.session(node)
    assert _set_node_max(session, 8)["source"] == "node"
    pattern = _learn(session, "p", range(10))
    assert _window(live_stack, node, pattern) == _entries(range(10))[-8:]


@pytest.mark.parametrize("session_value, expected", [
    (2, (8 + 9) / 2),      # the newest 2 of the stored 5
    (5, (5 + 6 + 7 + 8 + 9) / 5),
    (50, (5 + 6 + 7 + 8 + 9) / 5),   # at or above the maximum: the maximum
])
def test_predictions_average_the_session_window_capped_at_the_maximum(
        live_stack, server_persistence, session_value, expected):
    assert server_persistence == 5, "the expected values assume PERSISTENCE=5"
    node = new_node("test_persnode")
    pattern = _learn(live_stack.session(node), "p", range(10))
    reader = live_stack.session(node, config={"persistence": session_value})
    k = _predicted_k(reader, pattern)
    expect_fixed("PERS-NODE", k == pytest.approx(expected),
                 f"persistence {session_value} averaged k to {k} (expected {expected})")


def test_lowering_the_maximum_caps_reads_at_once_and_trims_on_the_next_learn(live_stack):
    node = new_node("test_persnode")
    session = live_stack.session(node)
    _set_node_max(session, 8)
    pattern = _learn(session, "p", range(10))
    assert len(_window(live_stack, node, pattern)) == 8

    _set_node_max(session, 3)
    # Stored windows are not rewritten when the maximum changes...
    assert _window(live_stack, node, pattern) == _entries(range(2, 10))
    # ...but reads follow it at once: the newest 3.
    assert _predicted_k(live_stack.session(node), pattern) == pytest.approx((7 + 8 + 9) / 3)

    # The next learn of the pattern trims its window to the new maximum.
    assert _learn(session, "p", range(10, 20)) == pattern
    assert _window(live_stack, node, pattern) == _entries([17, 18, 19])


def test_raising_the_maximum_lets_later_learns_keep_more(live_stack):
    node = new_node("test_persnode")
    session = live_stack.session(node)
    _set_node_max(session, 3)
    pattern = _learn(session, "p", range(5))
    assert _window(live_stack, node, pattern) == _entries([2, 3, 4])

    _set_node_max(session, 6)
    assert _learn(session, "p", range(5, 10)) == pattern
    assert _window(live_stack, node, pattern) == _entries([2, 3, 4, 5, 6, 7, 8, 9])[-6:]


def test_null_returns_the_node_to_the_server_value(live_stack, server_persistence):
    session = live_stack.session(new_node("test_persnode"))
    _set_node_max(session, 9)
    config = _set_node_max(session, None)
    assert (config["max_persistence"], config["source"]) == (server_persistence, "server")


def test_the_maximum_is_shared_by_every_session_of_the_node(live_stack):
    node = new_node("test_persnode")
    _set_node_max(live_stack.session(node), 7)
    assert _node_config(live_stack.session(node))["max_persistence"] == 7
    assert _node_config(live_stack.session(new_node("test_persnode")))["source"] == "server"


@pytest.mark.parametrize("value", [0, 101, "five"])
def test_an_out_of_range_maximum_is_refused(live_stack, value):
    session = live_stack.session(new_node("test_persnode"))
    resp = session.stack.http.post(session.url("/node-config"),
                                   json={"max_persistence": value}, timeout=30)
    assert resp.status_code == 422, resp.text


def test_auto_learn_and_observe_sequence_keep_the_node_maximum(live_stack, server_persistence):
    node = new_node("test_persnode")
    session = live_stack.session(node, config={"persistence": 2, "max_pattern_length": 10})
    learned = None
    for i in range(10):
        resp = session.observe([f"a{i}"], emotives={"k": float(i)})
        assert resp.status_code == 200, resp.text
        learned = resp.json().get("auto_learned_pattern") or learned
    assert learned, "max_pattern_length 10 did not auto-learn"
    assert _window(live_stack, node, learned) == _entries(range(10))[-server_persistence:]

    seq = live_stack.session(node, config={"persistence": 2})
    resp = seq.stack.http.post(seq.url("/observe-sequence"), json={
        "observations": [{"strings": [f"s{i}"], "emotives": {"k": float(i)}} for i in range(10)],
        "learn_at_end": True,
    }, timeout=60)
    assert resp.status_code == 200, resp.text
    pattern = resp.json()["final_learned_pattern"]
    assert _window(live_stack, node, pattern) == _entries(range(10))[-server_persistence:]


def test_clear_all_returns_the_node_to_the_server_value(live_stack, server_persistence):
    session = live_stack.session(new_node("test_persnode"))
    _set_node_max(session, 9)
    resp = session.stack.http.post(session.url("/clear-all"), timeout=60)
    assert resp.status_code == 200, resp.text
    config = _node_config(session)
    assert (config["max_persistence"], config["source"]) == (server_persistence, "server")
