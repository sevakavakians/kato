"""Backlog item 102 (DECISION-090): a full Redis refuses writes; KATO says so.

Redis holds what KATO cannot recompute: pattern frequencies, retirements and
sessions. Under the old `allkeys-lru` a full Redis evicted them without an
error. The shipped policy is now `noeviction`: a full Redis refuses every write
that needs memory. KATO answers those requests with a 503 STORAGE_ERROR (safe to
retry; nothing was stored) instead of a 500, and /health reports a Redis at 90%
or more of its limit and a policy that evicts.
"""

import time
from pathlib import Path

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("REDIS-102")]

REDIS_CONF = Path(__file__).resolve().parents[3] / "config" / "redis.conf"


def _error(resp) -> dict:
    try:
        return resp.json().get("error", {})
    except ValueError:
        return {}


def _refused(resp) -> bool:
    err = _error(resp)
    return (resp.status_code == 503 and err.get("code") == "STORAGE_ERROR"
            and err.get("recoverable") is True and err.get("context", {}).get("storage_type") == "redis")


def _node_keys(live_stack, kb_id: str) -> set[str]:
    return set(live_stack.redis().scan_iter(f"{kb_id}:*", count=1000))


def _health_issues(live_stack, holds, timeout: float = 30.0) -> list[str]:
    """/health issues once every worker has sampled Redis (each does every 10 s).

    Requests reach any worker, so this keeps asking until `holds(issues)` is
    true for several answers in a row, or the timeout passes.
    """
    deadline = time.monotonic() + timeout
    issues: list[str] = []
    in_a_row = 0
    while time.monotonic() < deadline:
        issues = requests.get(f"{live_stack.base_url}/health", timeout=10).json().get("issues", [])
        in_a_row = in_a_row + 1 if holds(issues) else 0
        if in_a_row >= 8:
            break
        time.sleep(0.5)
    return issues


def _mentions(text: str):
    return lambda issues: any(text in i for i in issues)


def test_full_redis_answers_503_and_stores_nothing(live_stack, faults):
    node = new_node("test_redis102")
    s = live_stack.session(node)
    for event in (["a"], ["b"]):
        assert s.observe(event).status_code == 200
    assert s.learn().status_code == 200
    assert s.observe(["c"]).status_code == 200
    assert s.observe(["d"]).status_code == 200
    predicting = live_stack.session(node)  # its observe of "a" predicts, and stores the predictions
    keys_before = _node_keys(live_stack, s.kb_id)
    stm_before = live_stack.session_record(s.session_id)["stm"]

    with faults.redis_full():
        answers = {
            "observe": s.observe(["e"]),
            "observe that predicts": predicting.observe(["a"]),
            "learn": s.learn(),
            "config": s.set_config({"recall_threshold": 0.3}),
            "create": requests.post(f"{live_stack.base_url}/sessions", json={"node_id": node}, timeout=30),
        }
        predictions = s.predictions()

    wrong = {op: f"{r.status_code} {r.text[:160]}" for op, r in answers.items() if not _refused(r)}
    expect_fixed("REDIS-102", not wrong, f"a request Redis refused did not answer 503 STORAGE_ERROR: {wrong}")
    assert predictions.status_code == 200, f"reads still work on a full Redis: {predictions.text[:200]}"
    assert live_stack.session_record(s.session_id)["stm"] == stm_before
    assert live_stack.session_record(predicting.session_id)["stm"] == []
    assert _node_keys(live_stack, s.kb_id) == keys_before, "a full Redis lost or gained keys"

    # Once Redis has room, the same requests succeed.
    assert s.observe(["e"]).status_code == 200
    learned = s.learn()
    assert learned.status_code == 200, learned.text
    assert live_stack.frequency(s.kb_id, learned.json()["pattern_name"]) == 1


def test_full_redis_loses_no_key(live_stack, faults):
    """With the shipped policy a full Redis keeps every key (passes before the fix too)."""
    s = live_stack.session(new_node("test_redis102"))
    for event in (["a"], ["b"]):
        assert s.observe(event).status_code == 200
    assert s.learn().status_code == 200
    keys_before = _node_keys(live_stack, s.kb_id)
    with faults.redis_full() as written:
        assert written > 0
    assert _node_keys(live_stack, s.kb_id) == keys_before
    assert live_stack.session_record(s.session_id) is not None


def test_health_reports_redis_near_its_limit(live_stack, faults):
    with faults.redis_near_full(95.0):
        issues = _health_issues(live_stack, _mentions("of maxmemory"))
    expect_fixed("REDIS-102", any("Redis memory at" in i and "of maxmemory" in i for i in issues),
                 f"Redis at 95% of maxmemory, /health issues were {issues}")


def test_health_reports_an_evicting_policy(live_stack, faults):
    with faults.redis_policy("allkeys-lru"):
        issues = _health_issues(live_stack, _mentions("allkeys-lru"))
    expect_fixed("REDIS-102", any("maxmemory-policy allkeys-lru evicts keys" in i for i in issues),
                 f"Redis running allkeys-lru, /health issues were {issues}")


def test_health_is_quiet_under_the_shipped_policy(live_stack):
    issues = _health_issues(live_stack, lambda issues: not _mentions("Redis")(issues))
    assert not _mentions("Redis")(issues), issues


def test_the_shipped_redis_config_refuses_instead_of_evicting():
    settings = dict(line.split(None, 1) for line in REDIS_CONF.read_text().splitlines()
                    if line.strip() and not line.startswith("#"))
    assert settings.get("maxmemory-policy", "").strip() == "noeviction", settings.get("maxmemory-policy")
