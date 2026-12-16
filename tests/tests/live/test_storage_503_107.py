"""Backlog item 107 (DECISION-075): the kato_ops read endpoints answer 503
STORAGE_ERROR when a store cannot answer.

GET /symbols/stats answered 500: its catch-all turned the StorageError into a
500. GET /symbols/affinity and GET /symbols/{symbol}/affinity answered 200 with
no affinity, because their reads returned {} when Redis failed. GET
/patterns/count answered 200 with pattern_count 0, because the count returned 0
when ClickHouse failed: indistinguishable from a node with no patterns.

Every failure is real: KATO's Redis user loses read access to one key prefix,
or its ClickHouse user loses SELECT on patterns_data (fixtures.faults), for the
duration of the request, and gets it back before the retry.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("STOR-107")]

BUG = "STOR-107"


@pytest.fixture
def taught(live_stack):
    """A node that learned alpha -> beta with an emotive, so it has symbol
    statistics, affinity and one pattern."""
    node = new_node("test_stor107")
    teacher = live_stack.session(node)
    for symbol in ("alpha", "beta"):
        resp = teacher.observe([symbol], emotives={"joy": 0.5})
        assert resp.status_code == 200, resp.text
    learn = teacher.learn()
    assert learn.status_code == 200, learn.text
    return node, teacher.kb_id


def _get(live_stack, path: str, node: str):
    return live_stack.http.get(f"{live_stack.base_url}{path}", params={"node_id": node}, timeout=30)


def _expect_503(resp, storage_type: str, operation: str) -> None:
    expect_fixed(BUG, resp.status_code == 503,
                 f"answered {resp.status_code}, not 503: {resp.text[:300]}")
    error = resp.json()["error"]
    assert error["code"] == "STORAGE_ERROR" and error["recoverable"] is True, resp.text[:300]
    assert error["context"]["storage_type"] == storage_type
    assert error["context"]["operation"] == operation


def test_symbol_stats_with_unreadable_symbols_answer_503(live_stack, faults, taught):
    node, kb_id = taught
    with faults.redis_deny_reads(f"{kb_id}:symbols:"):
        resp = _get(live_stack, "/symbols/stats", node)
    _expect_503(resp, "redis", "read symbol statistics")

    again = _get(live_stack, "/symbols/stats", node)
    assert again.status_code == 200, again.text
    assert set(again.json()["symbols"]) == {"alpha", "beta"}


def test_all_symbol_affinities_with_unreadable_affinity_answer_503(live_stack, faults, taught):
    node, kb_id = taught
    with faults.redis_deny_reads(f"{kb_id}:affinity:"):
        resp = _get(live_stack, "/symbols/affinity", node)
    _expect_503(resp, "redis", "read symbol affinity")

    again = _get(live_stack, "/symbols/affinity", node)
    assert again.status_code == 200, again.text
    assert set(again.json()["affinities"]) == {"alpha", "beta"}


def test_one_symbol_affinity_with_unreadable_affinity_answers_503(live_stack, faults, taught):
    node, kb_id = taught
    with faults.redis_deny_reads(f"{kb_id}:affinity:"):
        resp = _get(live_stack, "/symbols/alpha/affinity", node)
    _expect_503(resp, "redis", "read symbol affinity")

    again = _get(live_stack, "/symbols/alpha/affinity", node)
    assert again.status_code == 200, again.text
    assert again.json()["affinity"], "the learned emotive's affinity"


def test_pattern_count_with_unreadable_patterns_answers_503(live_stack, faults, taught):
    node, _ = taught
    with faults.clickhouse_revoke("SELECT", "kato.patterns_data"):
        resp = _get(live_stack, "/patterns/count", node)
    _expect_503(resp, "clickhouse", "count patterns_data")

    again = _get(live_stack, "/patterns/count", node)
    assert again.status_code == 200, again.text
    assert again.json()["pattern_count"] == 1


def test_a_node_without_patterns_still_counts_zero(live_stack):
    resp = _get(live_stack, "/patterns/count", new_node("test_stor107"))
    assert resp.status_code == 200, resp.text
    assert resp.json()["pattern_count"] == 0
