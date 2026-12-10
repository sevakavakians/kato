"""B3: a session save that fails is reported, never answered with success.

update_session caught every exception and returned False, and every endpoint
ignored the result: the client got 200 while the session in Redis still held
the old state. After a learn that meant the STM was never cleared, so the next
learn counted the same events again. clear-stm and clear-all reported a failed
save as 404 "not found" -- clear-all after it had wiped the node's memory. A
Redis read error was reported as 404 too, so clients recreated sessions that
still existed.

The fault: KATO may not write session records (kato:session:session-*); every
other key, and every read, still works. That fails exactly the save.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B3")]

SESSION_RECORDS = "kato:session:session-"


def _error(resp: requests.Response) -> dict:
    try:
        return resp.json().get("error") or {}
    except ValueError:
        return {}


def _stored_stm(live_stack, s) -> list:
    return live_stack.session_record(s.session_id)["stm"]


def test_observe_whose_save_fails_is_a_retryable_503(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    assert s.observe(["a"]).status_code == 200

    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = s.observe(["b"])

    expect_fixed("B3", resp.status_code == 503,
                 f"observe whose session save failed answered {resp.status_code}: {resp.text[:200]}")
    err = _error(resp)
    assert err.get("code") == "STORAGE_ERROR" and err.get("recoverable") is True, err
    assert err.get("recovery_suggestions", {}).get("retry_recommended") is True, err
    assert _stored_stm(live_stack, s) == [["a"]]

    retry = s.observe(["b"])
    assert retry.status_code == 200, retry.text
    assert _stored_stm(live_stack, s) == [["a"], ["b"]]


def test_observe_that_auto_learned_reports_the_pattern_and_is_not_retryable(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    assert s.set_config({"max_pattern_length": 2}).status_code == 200
    assert s.observe(["a"]).status_code == 200

    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = s.observe(["b"])

    expect_fixed("B3", resp.status_code == 500,
                 f"observe that auto-learned and could not save answered {resp.status_code}: {resp.text[:200]}")
    err = _error(resp)
    assert err.get("code") == "DATA_CONSISTENCY_ERROR" and err.get("recoverable") is False, err
    assert err.get("recovery_suggestions", {}).get("retry_recommended") is False, err
    name = err["context"]["persisted"]["auto_learned_pattern"]
    assert live_stack.frequency(s.kb_id, name) == 1


def test_learn_whose_save_fails_is_safe_to_retry(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    assert s.observe(["a"]).status_code == 200
    assert s.observe(["b"]).status_code == 200

    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = s.learn()

    expect_fixed("B3", resp.status_code == 503,
                 f"learn whose session save failed answered {resp.status_code}: {resp.text[:200]}")
    ctx = _error(resp).get("context", {})
    assert ctx.get("replay_safe") is True and ctx.get("pattern_name"), ctx
    name = ctx["pattern_name"]
    assert live_stack.frequency(s.kb_id, name) == 1
    assert _stored_stm(live_stack, s) == [["a"], ["b"]]

    retry = s.learn()
    assert retry.status_code == 200, retry.text
    assert retry.json()["pattern_name"] == name and retry.json()["replayed"] is True
    assert live_stack.frequency(s.kb_id, name) == 1, "the retry learned the pattern a second time"
    assert _stored_stm(live_stack, s) == []

    # A later observation of the same events is a new learn, not a replay.
    assert s.observe(["a"]).status_code == 200
    assert s.observe(["b"]).status_code == 200
    again = s.learn()
    assert again.status_code == 200 and again.json()["replayed"] is False
    assert live_stack.frequency(s.kb_id, name) == 2


def test_clear_stm_whose_save_fails_is_a_503_not_a_404(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    assert s.observe(["a"]).status_code == 200

    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = live_stack.http.post(s.url("/clear-stm"), timeout=30)

    expect_fixed("B3", resp.status_code == 503,
                 f"clear-stm whose save failed answered {resp.status_code}: {resp.text[:200]}")
    assert _stored_stm(live_stack, s) == [["a"]]


def test_clear_all_whose_save_fails_leaves_the_node_memory_intact(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    assert s.observe(["a"]).status_code == 200
    assert s.observe(["b"]).status_code == 200
    name = s.learn().json()["pattern_name"]
    assert s.observe(["c"]).status_code == 200
    live_stack.flush_async_inserts()
    rows_before = live_stack.count("patterns_data", s.kb_id)
    assert rows_before >= 1

    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = live_stack.http.post(s.url("/clear-all"), timeout=60)

    live_stack.flush_async_inserts()
    rows_after = live_stack.count("patterns_data", s.kb_id)
    expect_fixed("B3", rows_after == rows_before and live_stack.frequency(s.kb_id, name) == 1,
                 f"clear-all wiped the node's memory although its session save failed "
                 f"(patterns_data {rows_before} -> {rows_after}, answered {resp.status_code})")
    expect_fixed("B3", resp.status_code == 503,
                 f"clear-all whose save failed answered {resp.status_code}: {resp.text[:200]}")
    assert _stored_stm(live_stack, s) == [["c"]]


def test_config_update_whose_save_fails_is_a_503(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    assert s.set_config({"recall_threshold": 0.2}).status_code == 200

    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = s.set_config({"recall_threshold": 0.7})

    expect_fixed("B3", resp.status_code == 503,
                 f"config update whose save failed answered {resp.status_code}: {resp.text[:200]}")
    config = requests.get(s.url("/config"), timeout=30).json()["config"]
    assert config["recall_threshold"] == 0.2, config


def test_observe_sequence_that_learned_reports_its_patterns(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    body = {"observations": [{"strings": ["a", "b"]}, {"strings": ["c", "d"]}],
            "learn_after_each": True}

    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = live_stack.http.post(s.url("/observe-sequence"), json=body, timeout=60)

    expect_fixed("B3", resp.status_code == 500,
                 f"observe-sequence that learned and could not save answered {resp.status_code}: "
                 f"{resp.text[:200]}")
    err = _error(resp)
    assert err.get("code") == "DATA_CONSISTENCY_ERROR", err
    learned = err["context"]["persisted"]["learned_patterns"]
    assert len(learned) == 2
    for name in learned:
        assert live_stack.frequency(s.kb_id, name) == 1


def test_retire_whose_save_fails_is_a_503_and_safe_to_repeat(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    assert s.observe(["a"]).status_code == 200
    assert s.observe(["b"]).status_code == 200
    name = s.learn().json()["pattern_name"]

    with faults.redis_deny_writes(SESSION_RECORDS):
        resp = live_stack.http.post(s.url("/patterns/retire"), json={"pattern_ids": [name]}, timeout=30)

    expect_fixed("B3", resp.status_code == 503,
                 f"retire whose session save failed answered {resp.status_code}: {resp.text[:200]}")
    assert "retire_result" in _error(resp).get("context", {})
    retry = live_stack.http.post(s.url("/patterns/retire"), json={"pattern_ids": [name]}, timeout=30)
    assert retry.status_code == 200, retry.text


def test_redis_down_is_a_503_not_session_not_found(live_stack, faults):
    s = live_stack.session(new_node("test_b03"))
    assert s.observe(["a"]).status_code == 200

    with faults.paused("redis"):
        try:
            resp = requests.get(s.url("/stm"), timeout=25)
        except requests.exceptions.ReadTimeout:
            resp = None  # a build without Redis socket timeouts (P3) hangs here

    expect_fixed("B3", resp is not None, "GET /stm with Redis unreachable had no answer within 25 s")
    expect_fixed("B3", resp.status_code == 503,
                 f"GET /stm with Redis unreachable answered {resp.status_code}: {resp.text[:200]}")
    assert s.stm().json()["stm"] == [["a"]], "the session must survive the outage"
