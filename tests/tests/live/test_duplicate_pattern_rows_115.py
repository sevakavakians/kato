"""Backlog item 115 (DECISION-087): a pattern has one patterns_data row, and is counted once.

A re-learn finds the pattern's Redis frequency key, increments it and writes no
row. But a learn takes the pattern for new when that key is gone (a Redis loss,
an eviction, a manual delete) while ClickHouse keeps the pattern's row. It then
wrote a second, identical row into patterns_data, a plain MergeTree that keeps
duplicates, and every reader that counts rows counted the pattern twice:
GET /patterns/count (COUNT(*)) and finalize-training (patterns_processed).

The fix: the learn looks before writing (strictly: a failed check answers 503
and writes nothing), and the count and finalize-training count names, so a node
that already holds a second row from before the fix counts each pattern once.

The Redis loss is real: the node's Redis keys are deleted. A row from before the
fix is a real second row, copied in ClickHouse as the old learn wrote it.
"""

import pytest
from fixtures.endpoints import redis_client
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("ROWS-115")]

BUG = "ROWS-115"

P = [["p1"], ["p2"], ["p3"]]
Q = [["q1"], ["q2"], ["q3"]]


def _learn(live_stack, node: str, events, emotives=None, metadata=None) -> str:
    """Learn the events in a new session. The emotives and metadata go with the
    first event only, so the learn adds exactly one emotives entry."""
    s = live_stack.session(node)
    for index, event in enumerate(events):
        first = index == 0
        resp = s.observe(event, emotives=emotives if first else None,
                         metadata=metadata if first else None)
        assert resp.status_code == 200, resp.text
    resp = s.learn()
    assert resp.status_code == 200, resp.text
    live_stack.flush_async_inserts()
    return resp.json()["pattern_name"].removeprefix("PTRN|")


def _lose_redis(kb_id: str) -> None:
    r = redis_client()
    keys = list(r.scan_iter(match=f"{kb_id}:*", count=1000))
    assert keys, f"{kb_id} had no Redis keys to lose"
    r.delete(*keys)


def _copy_row(live_stack, kb_id: str, name: str) -> None:
    """A second row of the pattern, as a learn before the fix wrote it."""
    live_stack.ch(
        "INSERT INTO kato.patterns_data SELECT * FROM kato.patterns_data "
        "WHERE kb_id = {kb:String} AND name = {name:String} LIMIT 1",
        {"kb": kb_id, "name": name})
    live_stack.flush_async_inserts()
    assert live_stack.count("patterns_data", kb_id, name) == 2


def _pattern_count(live_stack, node: str) -> int:
    resp = live_stack.http.get(f"{live_stack.base_url}/patterns/count",
                               params={"node_id": node}, timeout=30)
    assert resp.status_code == 200, resp.text
    return resp.json()["pattern_count"]


def _predicted(live_stack, node: str, events) -> list[str]:
    s = live_stack.session(node)
    for event in events:
        assert s.observe(event).status_code == 200
    resp = s.predictions()
    assert resp.status_code == 200, resp.text
    return [p["name"].removeprefix("PTRN|") for p in resp.json()["predictions"]]


# -- the defect -----------------------------------------------------------------


def test_a_relearn_after_a_redis_loss_writes_no_second_row(live_stack):
    node = new_node("test_rows115")
    name = _learn(live_stack, node, P)
    kb_id = live_stack.session(node).kb_id
    assert live_stack.count("patterns_data", kb_id, name) == 1

    _lose_redis(kb_id)
    assert _learn(live_stack, node, P) == name

    rows = live_stack.count("patterns_data", kb_id, name)
    expect_fixed(BUG, rows == 1,
                 f"a re-learn after a Redis loss left {rows} patterns_data rows for one pattern")
    assert _pattern_count(live_stack, node) == 1
    # Redis had lost the pattern, so it counts it again from this learn.
    assert live_stack.frequency(kb_id, name) == 1
    assert redis_client().get(f"{kb_id}:global:total_unique_patterns") == "1"


def test_the_count_counts_a_pattern_with_two_rows_once(live_stack):
    node = new_node("test_rows115")
    p = _learn(live_stack, node, P)
    _learn(live_stack, node, Q)
    kb_id = live_stack.session(node).kb_id
    _copy_row(live_stack, kb_id, p)

    count = _pattern_count(live_stack, node)
    expect_fixed(BUG, count == 2,
                 f"GET /patterns/count answered {count} for a node holding 2 patterns, "
                 "one of them with two rows")


def test_finalize_training_processes_a_pattern_with_two_rows_once(live_stack):
    node = new_node("test_rows115")
    p = _learn(live_stack, node, P)
    _learn(live_stack, node, Q)
    s = live_stack.session(node)
    _copy_row(live_stack, s.kb_id, p)

    resp = live_stack.http.post(s.url("/finalize-training"), timeout=120)
    assert resp.status_code == 200, resp.text
    processed = resp.json()["patterns_processed"]
    expect_fixed(BUG, processed == 2,
                 f"finalize-training processed {processed} patterns on a node holding 2, "
                 "one of them with two rows")


def test_a_failed_check_answers_503_and_a_retry_stores_one_row(live_stack, faults):
    node = new_node("test_rows115")
    name = _learn(live_stack, node, P)
    kb_id = live_stack.session(node).kb_id
    _lose_redis(kb_id)

    s = live_stack.session(node)
    for event in P:
        assert s.observe(event).status_code == 200
    with faults.clickhouse_revoke("SELECT", "kato.patterns_data"):
        resp = s.learn()
    live_stack.flush_async_inserts()
    rows = live_stack.count("patterns_data", kb_id, name)
    expect_fixed(BUG, resp.status_code == 503 and rows == 1,
                 f"a learn that could not check patterns_data answered {resp.status_code} "
                 f"and left {rows} rows: {resp.text[:300]}")
    error = resp.json()["error"]
    assert error["code"] == "STORAGE_ERROR" and error["recoverable"] is True, resp.text[:300]
    assert error["context"]["storage_type"] == "clickhouse"
    assert error["context"]["operation"] == "read patterns_data"
    # Nothing of the failed learn is kept: the claim was given back.
    assert live_stack.frequency(kb_id, name) == 0

    assert _learn(live_stack, node, P) == name
    assert live_stack.count("patterns_data", kb_id, name) == 1
    assert live_stack.frequency(kb_id, name) == 1


# -- guards: what already worked keeps working ------------------------------------


def test_a_normal_relearn_keeps_one_row_at_frequency_two(live_stack):
    node = new_node("test_rows115")
    name = _learn(live_stack, node, P)
    assert _learn(live_stack, node, P) == name
    kb_id = live_stack.session(node).kb_id
    assert live_stack.count("patterns_data", kb_id, name) == 1
    assert live_stack.frequency(kb_id, name) == 2
    assert _pattern_count(live_stack, node) == 1


def test_a_new_pattern_after_a_redis_loss_is_stored_and_predicted(live_stack):
    node = new_node("test_rows115")
    _learn(live_stack, node, P)
    kb_id = live_stack.session(node).kb_id
    _lose_redis(kb_id)

    q = _learn(live_stack, node, Q)
    assert live_stack.count("patterns_data", kb_id, q) == 1
    assert live_stack.frequency(kb_id, q) == 1
    assert _predicted(live_stack, node, Q[:2]).count(q) == 1


def test_a_relearn_after_a_redis_loss_keeps_the_stored_history(live_stack):
    node = new_node("test_rows115")
    name = _learn(live_stack, node, P, emotives={"joy": 0.5}, metadata={"source": "first"})
    kb_id = live_stack.session(node).kb_id
    _lose_redis(kb_id)

    assert _learn(live_stack, node, P, emotives={"joy": -0.5},
                  metadata={"source": "second"}) == name
    row = live_stack.metadata_row(kb_id, name)
    joys = sorted(entry["joy"] for entry in row["emotives"])
    assert joys == [-0.5, 0.5], row["emotives"]
    assert sorted(row["metadata"]["source"]) == ["first", "second"], row["metadata"]
    assert _predicted(live_stack, node, P[:2]).count(name) == 1
