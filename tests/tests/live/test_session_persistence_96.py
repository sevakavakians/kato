"""Backlog item 96 (DECISION-071): a session's persistence sets its emotive window.

`persistence` limits how many emotive entries a pattern's stored window keeps.
The session field was validated (1-100) and echoed by GET config, but nothing
read it: every learn trimmed the window to the server's PERSISTENCE. Now a learn
keeps the learning session's number of entries, on every learn path (the learn
endpoint, auto-learn, observe-sequence). The window is stored with the pattern,
so every session that later reads the pattern sees it trimmed. A session that
does not set persistence keeps the server's PERSISTENCE.
"""

import threading

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("PERS-96")]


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


def _learn(session, prefix: str, values) -> str:
    """Observe one event per value, each carrying emotive k=value, then learn."""
    for i, value in enumerate(values):
        resp = session.observe([f"{prefix}{i}"], emotives={"k": float(value)})
        assert resp.status_code == 200, resp.text
    resp = session.learn()
    assert resp.status_code == 200, resp.text
    return resp.json()["pattern_name"]


@pytest.fixture
def server_persistence(live_stack) -> int:
    """The server's PERSISTENCE, as a session without its own value resolves it."""
    return _config(live_stack.session(new_node("test_pers96")))["persistence"]


@pytest.mark.parametrize("persistence", [2, 8])
def test_learn_keeps_the_session_window(live_stack, server_persistence, persistence):
    assert persistence != server_persistence
    node = new_node("test_pers96")
    session = live_stack.session(node, config={"persistence": persistence})
    assert _config(session)["persistence"] == persistence
    pattern = _learn(session, "p", range(10))
    window = _window(live_stack, node, pattern)
    expect_fixed("PERS-96", window == _entries(range(10))[-persistence:],
                 f"session persistence {persistence} (server {server_persistence}) "
                 f"stored {len(window)} entries: {window}")


def test_a_session_without_the_setting_keeps_the_server_window(live_stack, server_persistence):
    node = new_node("test_pers96")
    pattern = _learn(live_stack.session(node), "p", range(10))
    assert _window(live_stack, node, pattern) == _entries(range(10))[-server_persistence:]


def test_each_learn_trims_the_shared_window_to_its_own_session(live_stack):
    node = new_node("test_pers96")
    wide = live_stack.session(node, config={"persistence": 8})
    narrow = live_stack.session(node, config={"persistence": 3})

    pattern = _learn(wide, "s", [0, 1, 2, 3])
    assert _window(live_stack, node, pattern) == _entries([0, 1, 2, 3])

    # The same events learned again by a session keeping 3 entries.
    assert _learn(narrow, "s", [10, 11, 12, 13]) == pattern
    window = _window(live_stack, node, pattern)
    expect_fixed("PERS-96", window == _entries([11, 12, 13]),
                 f"a re-learn by a persistence-3 session left {window}")

    # And again by the session keeping 8: the window grows back from what is stored.
    assert _learn(wide, "s", [20, 21, 22, 23]) == pattern
    assert _window(live_stack, node, pattern) == _entries([11, 12, 13, 20, 21, 22, 23])


def test_another_session_predicts_from_the_trimmed_window(live_stack):
    node = new_node("test_pers96")
    pattern = _learn(live_stack.session(node, config={"persistence": 2}), "p", range(10))

    reader = live_stack.session(node)
    for symbol in ("p0", "p1"):
        assert reader.observe([symbol]).status_code == 200
    resp = reader.predictions()
    assert resp.status_code == 200, resp.text
    emotives = {p["name"].removeprefix("PTRN|"): p["emotives"] for p in resp.json()["predictions"]}
    name = pattern.removeprefix("PTRN|")
    assert name in emotives, f"{pattern} not predicted: {list(emotives)}"
    expect_fixed("PERS-96", emotives[name].get("k") == pytest.approx(8.5),
                 f"the reader's prediction averaged k to {emotives[name]} (expected 8.5, "
                 f"the mean of the 2 entries the learning session keeps)")


def test_auto_learn_keeps_the_session_window(live_stack):
    node = new_node("test_pers96")
    session = live_stack.session(node, config={"persistence": 2, "max_pattern_length": 6})
    learned = None
    for i in range(6):
        resp = session.observe([f"a{i}"], emotives={"k": float(i)})
        assert resp.status_code == 200, resp.text
        learned = resp.json().get("auto_learned_pattern") or learned
    assert learned, "max_pattern_length 6 did not auto-learn"
    window = _window(live_stack, node, learned)
    expect_fixed("PERS-96", window == _entries([4, 5]),
                 f"auto-learn in a persistence-2 session stored {window}")


def test_observe_sequence_learn_at_end_keeps_the_session_window(live_stack):
    node = new_node("test_pers96")
    session = live_stack.session(node, config={"persistence": 2})
    observations = [{"strings": [f"q{i}"], "emotives": {"k": float(i)}} for i in range(6)]
    resp = live_stack.http.post(session.url("/observe-sequence"), timeout=60,
                                json={"observations": observations, "learn_at_end": True})
    assert resp.status_code == 200, resp.text
    pattern = resp.json()["final_learned_pattern"]
    window = _window(live_stack, node, pattern)
    expect_fixed("PERS-96", window == _entries([4, 5]),
                 f"observe-sequence learn_at_end in a persistence-2 session stored {window}")


def test_observe_sequence_learn_after_each_keeps_the_session_window(live_stack):
    """The same two-symbol event learned six times: one entry per learn."""
    node = new_node("test_pers96")
    session = live_stack.session(node, config={"persistence": 2})
    observations = [{"strings": ["x", "y"], "emotives": {"k": float(i)}} for i in range(6)]
    resp = live_stack.http.post(session.url("/observe-sequence"), timeout=60,
                                json={"observations": observations, "learn_after_each": True})
    assert resp.status_code == 200, resp.text
    learned = resp.json()["auto_learned_patterns"]
    assert len(learned) == 6 and len(set(learned)) == 1, learned
    window = _window(live_stack, node, learned[0])
    expect_fixed("PERS-96", window == _entries([4, 5]),
                 f"learn_after_each in a persistence-2 session stored {window}")


def test_concurrent_sessions_keep_their_own_windows(live_stack):
    """Every session of a node shares one processor: the value must travel with
    each learn, never sit on the processor where another session's learn reads it."""
    node = new_node("test_pers96")
    rounds = 4
    sessions = {2: live_stack.session(node, config={"persistence": 2}),
                7: live_stack.session(node, config={"persistence": 7})}
    results: dict[tuple[int, int], object] = {}

    for r in range(rounds):
        for p, session in sessions.items():
            for i in range(10):
                assert session.observe([f"c{p}r{r}e{i}"], emotives={"k": float(i)}).status_code == 200
        barrier = threading.Barrier(len(sessions))

        def learn(p, session, r=r, barrier=barrier):
            barrier.wait()
            results[(r, p)] = session.learn()

        threads = [threading.Thread(target=learn, args=(p, s)) for p, s in sessions.items()]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=120)

    wrong = []
    for (r, p), resp in sorted(results.items()):
        assert resp.status_code == 200, resp.text
        window = _window(live_stack, node, resp.json()["pattern_name"])
        if window != _entries(range(10))[-p:]:
            wrong.append(f"round {r}, persistence {p}: {len(window)} entries")
    assert len(results) == rounds * len(sessions)
    expect_fixed("PERS-96", not wrong, "; ".join(wrong))
