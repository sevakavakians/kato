"""Backlog item 106 (DECISION-074): store failures on GET /pattern and on the
prediction path's Redis reads answer 503 STORAGE_ERROR.

GET /pattern answered 404 "not found" when ClickHouse could not read the pattern,
200 without emotives when it could not read the metadata, 200 with frequency 0
when Redis could not read the frequency, and 500 when Redis could not read the
retirement records.

Predictions answered 200 with every candidate's frequency 1 when Redis could not
read the frequencies (the failed read gave 0s, counted as "learned once"), 200
with priors taken against zero totals when it could not read the global
counters, and 500 when it could not read the retirement records.

Every failure is real: KATO's ClickHouse user loses one privilege, or its Redis
user loses read access to one key prefix (fixtures.faults), for the duration of
the request, and gets it back before the retry.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("STOR-106")]

BUG = "STOR-106"


def _observe(session, *events, emotives=None):
    for event in events:
        resp = session.observe(event, emotives=emotives)
        assert resp.status_code == 200, resp.text


class SimpleNode:
    """A taught node: its id, kb_id, learned pattern and a matching reader session."""

    def __init__(self, node, kb_id, pattern, reader):
        self.node, self.kb_id, self.pattern, self.reader = node, kb_id, pattern, reader


@pytest.fixture
def taught(live_stack):
    """A node that learned alpha -> beta -> gamma twice (frequency 2), with an
    emotive, and a reader session whose STM matches it."""
    node = new_node("test_stor106")
    teacher = live_stack.session(node)
    for _ in range(2):
        _observe(teacher, ["alpha"], ["beta"], ["gamma"], emotives={"joy": 0.5})
        learn = teacher.learn()
        assert learn.status_code == 200, learn.text
    reader = live_stack.session(node)
    _observe(reader, ["alpha"], ["beta"])
    return SimpleNode(node, teacher.kb_id, learn.json()["pattern_name"], reader)


def _get_pattern(live_stack, t: SimpleNode, pattern: str | None = None):
    name = (pattern or t.pattern).removeprefix("PTRN|")
    return live_stack.http.get(f"{live_stack.base_url}/pattern/{name}",
                               params={"node_id": t.node}, timeout=30)


def _expect_503(resp, storage_type: str, operation: str) -> None:
    expect_fixed(BUG, resp.status_code == 503,
                 f"answered {resp.status_code}, not 503: {resp.text[:300]}")
    error = resp.json()["error"]
    assert error["code"] == "STORAGE_ERROR" and error["recoverable"] is True, resp.text[:300]
    assert error["context"]["storage_type"] == storage_type
    assert error["context"]["operation"] == operation


def _stored(live_stack, t: SimpleNode) -> dict:
    resp = _get_pattern(live_stack, t)
    assert resp.status_code == 200, resp.text
    return resp.json()["pattern"]["pattern"]


# -- GET /pattern -----------------------------------------------------------------

def test_get_pattern_with_unreadable_pattern_data_answers_503(live_stack, faults, taught):
    with faults.clickhouse_revoke("SELECT", "kato.patterns_data"):
        resp = _get_pattern(live_stack, taught)
    _expect_503(resp, "clickhouse", "read patterns_data")
    assert _stored(live_stack, taught)["frequency"] == 2


def test_get_pattern_with_unreadable_metadata_answers_503(live_stack, faults, taught):
    with faults.clickhouse_revoke("SELECT", "kato.patterns_metadata"):
        resp = _get_pattern(live_stack, taught)
    _expect_503(resp, "clickhouse", "read patterns_metadata")
    emotives = _stored(live_stack, taught)["emotives"]
    assert emotives and all(entry == {"joy": 0.5} for entry in emotives), emotives


def test_get_pattern_with_unreadable_frequency_answers_503(live_stack, faults, taught):
    with faults.redis_deny_reads(f"{taught.kb_id}:frequency:"):
        resp = _get_pattern(live_stack, taught)
    _expect_503(resp, "redis", "read pattern frequencies")
    assert _stored(live_stack, taught)["frequency"] == 2


def test_get_pattern_with_unreadable_retirement_answers_503(live_stack, faults, taught):
    with faults.redis_deny_access(f"{taught.kb_id}:retired_patterns"):
        resp = _get_pattern(live_stack, taught)
    _expect_503(resp, "redis", "read retired patterns")
    assert _stored(live_stack, taught)["retired"] is False


def test_a_missing_pattern_is_still_404(live_stack, taught):
    resp = _get_pattern(live_stack, taught, pattern="0" * 40)
    assert resp.status_code == 404, resp.text


# -- predictions --------------------------------------------------------------------

def test_predictions_with_unreadable_frequencies_answer_503(live_stack, faults, taught):
    with faults.redis_deny_reads(f"{taught.kb_id}:frequency:"):
        resp = taught.reader.predictions()
    _expect_503(resp, "redis", "read pattern frequencies")

    again = taught.reader.predictions()
    assert again.status_code == 200, again.text
    (prediction,) = again.json()["predictions"]
    assert prediction["frequency"] == 2


def test_predictions_with_unreadable_global_counters_answer_503(live_stack, faults, taught):
    with faults.redis_deny_reads(f"{taught.kb_id}:global:"):
        resp = taught.reader.predictions()
    _expect_503(resp, "redis", "read global statistics")
    assert taught.reader.predictions().status_code == 200


def test_predictions_with_unreadable_retirement_answer_503(live_stack, faults, taught):
    with faults.redis_deny_access(f"{taught.kb_id}:retired_patterns"):
        resp = taught.reader.predictions()
    _expect_503(resp, "redis", "read retired patterns")
    assert taught.reader.predictions().status_code == 200
