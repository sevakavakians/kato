"""Backlog item 103 (DECISION-082): GET /pattern and predictions report the same
frequency for a pattern whose Redis frequency counter is missing.

A pattern found in ClickHouse was learned at least once, so predictions count a
missing counter as 1 and log a warning. GET /pattern answered 0 for the same
pattern and logged nothing.

The counter is lost for real: the test deletes the pattern's
{kb_id}:frequency:{name} key from the stack's Redis, as a Redis loss does.
"""

import re
import uuid

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("FREQ-103")]

BUG = "FREQ-103"
EVENTS = (["alpha"], ["beta"], ["gamma"])


class TaughtNode:
    """A node that learned EVENTS: its id, kb_id and the pattern's bare hash."""

    def __init__(self, node: str, kb_id: str, name: str):
        self.node, self.kb_id, self.name = node, kb_id, name


def _teach(live_stack, times: int) -> TaughtNode:
    node = new_node("test_freq103")
    teacher = live_stack.session(node)
    name = None
    for _ in range(times):
        for event in EVENTS:
            resp = teacher.observe(event)
            assert resp.status_code == 200, resp.text
        learn = teacher.learn()
        assert learn.status_code == 200, learn.text
        name = learn.json()["pattern_name"].removeprefix("PTRN|")
    assert live_stack.frequency(teacher.kb_id, name) == times
    return TaughtNode(node, teacher.kb_id, name)


def _lose_frequency(live_stack, taught: TaughtNode) -> None:
    key = f"{taught.kb_id}:frequency:{taught.name}"
    assert live_stack.redis().delete(key) == 1, f"{key} was not there to lose"


def _get_pattern(live_stack, taught: TaughtNode) -> dict:
    resp = live_stack.http.get(f"{live_stack.base_url}/pattern/{taught.name}",
                               params={"node_id": taught.node}, timeout=30)
    assert resp.status_code == 200, resp.text
    return resp.json()["pattern"]["pattern"]


def _predicted_frequency(live_stack, taught: TaughtNode) -> int:
    reader = live_stack.session(taught.node)
    for event in EVENTS[:2]:
        resp = reader.observe(event)
        assert resp.status_code == 200, resp.text
    resp = reader.predictions()
    assert resp.status_code == 200, resp.text
    matches = [p for p in resp.json()["predictions"]
               if p["name"].removeprefix("PTRN|") == taught.name]
    assert len(matches) == 1, f"the pattern was not predicted once: {resp.json()['predictions']}"
    return matches[0]["frequency"]


def _logs_through_now(live_stack, kato_logs, mark: str) -> str:
    """KATO's logs since mark, read once a request sent now has reached them, so
    every line written before this call is in the answer."""
    probe = uuid.uuid4().hex
    live_stack.http.get(f"{live_stack.base_url}/health", params={"probe": probe}, timeout=10)
    return kato_logs.assert_seen(mark, probe)


def _get_pattern_warning(taught: TaughtNode) -> str:
    return (rf"Pattern {taught.name} of {re.escape(taught.kb_id)} has no frequency in Redis "
            r"-- possible Redis data loss")


# -- A lost counter -----------------------------------------------------------------

def test_get_pattern_counts_a_lost_frequency_as_learned_once(live_stack):
    taught = _teach(live_stack, times=2)
    assert _get_pattern(live_stack, taught)["frequency"] == 2

    _lose_frequency(live_stack, taught)

    frequency = _get_pattern(live_stack, taught)["frequency"]
    expect_fixed(BUG, frequency == 1,
                 f"GET /pattern reported frequency {frequency} for a stored pattern whose "
                 f"Redis counter was lost; a stored pattern was learned at least once")


def test_get_pattern_and_predictions_agree_on_a_lost_frequency(live_stack):
    taught = _teach(live_stack, times=2)
    _lose_frequency(live_stack, taught)

    predicted = _predicted_frequency(live_stack, taught)
    assert predicted == 1, f"predictions counted the lost frequency as {predicted}, not 1"
    read = _get_pattern(live_stack, taught)["frequency"]
    expect_fixed(BUG, read == predicted,
                 f"GET /pattern reported frequency {read} where predictions use {predicted}")


def test_get_pattern_logs_a_lost_frequency(live_stack, kato_logs):
    taught = _teach(live_stack, times=1)
    _lose_frequency(live_stack, taught)

    mark = kato_logs.mark()
    _get_pattern(live_stack, taught)
    logs = _logs_through_now(live_stack, kato_logs, mark)

    expect_fixed(BUG, re.search(_get_pattern_warning(taught), logs) is not None,
                 "GET /pattern counted a lost frequency without logging the possible Redis "
                 "data loss, as predictions do")


# -- Guards: a recorded counter is reported as it is ---------------------------------

def test_a_recorded_frequency_is_reported_by_both(live_stack):
    taught = _teach(live_stack, times=3)

    assert _get_pattern(live_stack, taught)["frequency"] == 3
    assert _predicted_frequency(live_stack, taught) == 3


def test_a_recorded_frequency_logs_no_warning(live_stack, kato_logs):
    taught = _teach(live_stack, times=1)

    mark = kato_logs.mark()
    assert _get_pattern(live_stack, taught)["frequency"] == 1
    assert _predicted_frequency(live_stack, taught) == 1
    logs = _logs_through_now(live_stack, kato_logs, mark)

    warnings = [line for line in logs.splitlines()
                if taught.kb_id in line and "no frequency in Redis" in line]
    assert not warnings, f"a recorded frequency was reported as lost: {warnings}"
