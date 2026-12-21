"""Backlog item 100 (DECISION-093): a retirement survives a Redis loss.

A node's retirements lived only in the Redis hash {kb_id}:retired_patterns: a
Redis loss (or a rehydrate, which could not restore them) brought retired
patterns back into predictions and let purged ones be learned again. They are
now recorded in ClickHouse (kato.retired_patterns) before Redis, and
scripts/rehydrate_redis.py puts the tombstones back. Tombstones written before
that, in Redis only, are copied to ClickHouse when KATO first opens the node.

Each case acts, loses the node's Redis keys, runs the rehydrate script (from
this checkout, against the live-test stack), and checks.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from fixtures.endpoints import get_endpoints, redis_client
from fixtures.livestack import expect_fixed, kb_id_for, new_node

from kato.representations.pattern import Pattern

pytestmark = [pytest.mark.live, pytest.mark.bug("RETIRE-100")]

REPO = Path(__file__).resolve().parents[3]
EVENTS = (["a"], ["b"])


def _observe(session, events=EVENTS):
    for event in events:
        assert session.observe(list(event)).status_code == 200


def _learned(live_stack, session) -> str:
    _observe(session)
    resp = session.learn()
    assert resp.status_code == 200, resp.text
    live_stack.flush_async_inserts()
    return resp.json()["pattern_name"].removeprefix("PTRN|")


def _post(live_stack, session, path: str, body: dict):
    return live_stack.http.post(session.url(path), json=body, timeout=60)


def _lose_redis(kb_id: str) -> None:
    r = redis_client()
    keys = list(r.scan_iter(match=f"{kb_id}:*", count=1000))
    if keys:
        r.delete(*keys)


def _rehydrate(kb_id: str) -> str:
    ep = get_endpoints()
    result = subprocess.run(
        [sys.executable, str(REPO / "scripts/rehydrate_redis.py"), "--kb-ids", kb_id,
         "--clickhouse-host", ep.clickhouse_host, "--clickhouse-port", str(ep.clickhouse_port),
         "--clickhouse-user", ep.clickhouse_user, "--clickhouse-password", ep.clickhouse_password,
         "--redis-url", ep.redis_url],
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout[-800:] + result.stderr[-800:]
    return result.stdout


def _relearn_status(live_stack, node: str) -> int:
    """Learn the pattern again, from a fresh session: a refused learn keeps its STM."""
    session = live_stack.session(node)
    _observe(session)
    return session.learn().status_code


def _predicted(live_stack, node: str) -> set[str]:
    reader = live_stack.session(node)
    assert reader.observe(["a"]).status_code == 200
    resp = reader.predictions()
    assert resp.status_code == 200, resp.text
    return {p["name"].removeprefix("PTRN|") for p in resp.json()["predictions"]}


def test_a_retired_pattern_stays_retired_after_a_redis_loss(live_stack):
    s = live_stack.session(new_node("test_retire100"))
    name = _learned(live_stack, s)
    assert _post(live_stack, s, "/patterns/retire", {"pattern_ids": [name]}).status_code == 200

    _lose_redis(s.kb_id)
    _rehydrate(s.kb_id)

    problems = []
    if name in _predicted(live_stack, s.node_id):
        problems.append("the retired pattern is predicted again")
    status = _relearn_status(live_stack, s.node_id)
    if status != 409:
        problems.append(f"learning the retired pattern answered {status}, not 409")
    expect_fixed("RETIRE-100", not problems, "after a Redis loss and a rehydrate: " + "; ".join(problems))


def test_a_purged_pattern_cannot_be_learned_again_after_a_redis_loss(live_stack):
    s = live_stack.session(new_node("test_retire100"))
    name = _learned(live_stack, s)
    assert _post(live_stack, s, "/patterns/retire", {"pattern_ids": [name]}).status_code == 200
    purged = _post(live_stack, s, "/patterns/purge", {"pattern_ids": [name]})
    assert purged.status_code == 200, purged.text
    assert _relearn_status(live_stack, s.node_id) == 409, "before the loss the purge tombstone refuses a re-learn"

    _lose_redis(s.kb_id)
    _rehydrate(s.kb_id)

    status = _relearn_status(live_stack, s.node_id)
    expect_fixed("RETIRE-100", status == 409,
                 f"after a Redis loss and a rehydrate, learning the purged pattern answered {status}, not 409")


def test_a_tombstone_written_before_the_upgrade_is_kept_once_kato_opens_the_node(live_stack):
    """A retirement only Redis held (as before this change) is copied to ClickHouse."""
    node = new_node("test_retire100")
    kb_id = kb_id_for(node)
    name = Pattern([["a"], ["b"]]).name
    # Before any request: KATO opens the node with the session below.
    redis_client().hset(f"{kb_id}:retired_patterns", name, '{"state":"retired"}')
    s = live_stack.session(node)
    _observe(s)
    assert s.learn().status_code == 409

    _lose_redis(s.kb_id)
    _rehydrate(s.kb_id)

    status = _relearn_status(live_stack, s.node_id)
    expect_fixed("RETIRE-100", status == 409,
                 f"a tombstone from before the upgrade was lost with Redis: learning it answered {status}")


def test_an_un_retired_pattern_stays_learnable_after_a_redis_loss(live_stack):
    s = live_stack.session(new_node("test_retire100"))
    name = _learned(live_stack, s)
    assert _post(live_stack, s, "/patterns/retire", {"pattern_ids": [name]}).status_code == 200
    assert _post(live_stack, s, "/patterns/un-retire", {"pattern_ids": [name]}).status_code == 200

    _lose_redis(s.kb_id)
    _rehydrate(s.kb_id)

    assert name in _predicted(live_stack, s.node_id)
    assert _relearn_status(live_stack, s.node_id) == 200


def test_clear_all_forgets_retirements(live_stack):
    s = live_stack.session(new_node("test_retire100"))
    name = _learned(live_stack, s)
    assert _post(live_stack, s, "/patterns/retire", {"pattern_ids": [name]}).status_code == 200
    assert live_stack.http.post(s.url("/clear-all"), timeout=60).status_code == 200

    _lose_redis(s.kb_id)
    _rehydrate(s.kb_id)

    assert _relearn_status(live_stack, s.node_id) == 200
