"""Backlog items 89 and 90 (DECISION-073): a ClickHouse failure is a 503.

The documented contract: a store that cannot answer fails the request with 503
STORAGE_ERROR, recoverable, with nothing durable done, so the same request can
be sent again.

89: with SELECT revoked on patterns_data, predictions answered 200 with none;
with SELECT revoked on patterns_metadata, 200 with predictions whose emotives
were empty; an observe answered 200 and stored empty predictions.

90: with INSERT revoked on patterns_data, a learn answered 500. A 503 alone would
not have been honest: the new-pattern claim stayed in Redis, so the retry
counted the pattern twice, and the failed row stayed in the worker's insert
buffer, so that worker's next learn wrote it.

Every failure here is real: KATO's ClickHouse user loses one privilege for the
duration of the request (fixtures.faults), and gets it back before the retry.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node, pin_all_workers

pytestmark = [pytest.mark.live, pytest.mark.bug("STOR-89-90")]

BUG = "STOR-89-90"
DATA = "kato.patterns_data"
METADATA = "kato.patterns_metadata"


def _observe(session, *events, emotives=None):
    for event in events:
        resp = session.observe(event, emotives=emotives)
        assert resp.status_code == 200, resp.text


def _taught(live_stack) -> str:
    """A node that has learned alpha -> beta -> gamma, with an emotive."""
    node = new_node("test_stor")
    teacher = live_stack.session(node)
    _observe(teacher, ["alpha"], ["beta"], ["gamma"], emotives={"joy": 0.5})
    learn = teacher.learn()
    assert learn.status_code == 200, learn.text
    return node


def _storage_error(resp) -> dict:
    try:
        return resp.json().get("error") or {}
    except ValueError:
        return {}


def _expect_503(resp, operation: str) -> None:
    expect_fixed(BUG, resp.status_code == 503,
                 f"answered {resp.status_code}, not 503: {resp.text[:300]}")
    error = _storage_error(resp)
    assert error.get("code") == "STORAGE_ERROR", resp.text[:300]
    assert error.get("recoverable") is True
    assert error["context"]["storage_type"] == "clickhouse"
    assert error["context"]["operation"] == operation


def _stm(live_stack, session) -> list:
    return live_stack.session_record(session.session_id)["stm"]


# -- item 89: predictions -------------------------------------------------------

@pytest.mark.parametrize("events", [[["alpha"], ["beta"]], [["alpha"]]],
                         ids=["several-symbols", "one-symbol"])
def test_predictions_with_unreadable_patterns_answer_503(live_stack, faults, events):
    reader = live_stack.session(_taught(live_stack))
    _observe(reader, *events)
    with faults.clickhouse_revoke("SELECT", DATA):
        resp = reader.predictions()
    _expect_503(resp, "read patterns_data")

    again = reader.predictions()
    assert again.status_code == 200, again.text
    assert again.json()["predictions"], "after the outage the same request predicts"


def test_predictions_with_unreadable_metadata_answer_503(live_stack, faults):
    reader = live_stack.session(_taught(live_stack))
    _observe(reader, ["alpha"], ["beta"])
    with faults.clickhouse_revoke("SELECT", METADATA):
        resp = reader.predictions()
    _expect_503(resp, "read patterns_metadata")

    again = reader.predictions()
    assert again.status_code == 200, again.text
    (prediction,) = again.json()["predictions"]
    assert prediction["emotives"] == {"joy": 0.5}


def test_observe_whose_predictions_cannot_be_read_answers_503(live_stack, faults):
    reader = live_stack.session(_taught(live_stack))
    _observe(reader, ["alpha"])
    with faults.clickhouse_revoke("SELECT", DATA):
        resp = reader.observe(["beta"])
    _expect_503(resp, "read patterns_data")
    assert _stm(live_stack, reader) == [["alpha"]], "the refused observe changed the STM"

    again = reader.observe(["beta"])
    assert again.status_code == 200, again.text
    assert _stm(live_stack, reader) == [["alpha"], ["beta"]], "the re-sent event is in the STM once"


# -- item 90: a refused learn insert -------------------------------------------

def test_refused_learn_insert_answers_503_and_its_retry_learns_once(live_stack, faults):
    node = new_node("test_stor")
    workers = pin_all_workers(live_stack.base_url, live_stack.workers())
    try:
        worker = workers[min(workers)]
        first = live_stack.session(node)
        second = live_stack.session(node)

        def send(session, method, path, **kwargs):
            return worker.request(method, f"/sessions/{session.session_id}{path}", **kwargs)

        for symbol in ("x1", "x2"):
            assert send(first, "POST", "/observe", json={"strings": [symbol]}).status_code == 200
        with faults.clickhouse_revoke("INSERT", DATA):
            # Sent on the pinned connection without the pin check: an unhandled
            # 500 (the bug) makes the server close the connection, and the check
            # would raise before the status is asserted. The requests below
            # check the pin, so a replaced connection still fails the test.
            refused = worker.client.request("POST", f"/sessions/{first.session_id}/learn")
        expect_fixed(BUG, refused.status_code == 503,
                     f"a refused insert answered {refused.status_code}, not 503: {refused.text[:300]}")
        assert _storage_error(refused)["context"]["operation"] == "insert patterns_data"
        assert _stm(live_stack, first) == [["x1"], ["x2"]], "the STM is kept for the retry"

        r = live_stack.redis()
        claims = list(r.scan_iter(match=f"{first.kb_id}:frequency:*"))
        expect_fixed(BUG, claims == [], f"the refused learn left its claim in Redis: {claims}")

        # The same worker learns another pattern of the node. Its insert must not
        # carry the refused learn's row along.
        for symbol in ("y1", "y2"):
            assert send(second, "POST", "/observe", json={"strings": [symbol]}).status_code == 200
        other = send(second, "POST", "/learn")
        assert other.status_code == 200, other.text
        live_stack.flush_async_inserts()
        rows = live_stack.count("patterns_data", first.kb_id)
        expect_fixed(BUG, rows == 1,
                     f"after the refused learn and one other, the node has {rows} pattern rows, not 1")

        retry = send(first, "POST", "/learn")
        assert retry.status_code == 200, retry.text
        name = retry.json()["pattern_name"].removeprefix("PTRN|")
        live_stack.flush_async_inserts()
        assert live_stack.count("patterns_data", first.kb_id, name) == 1
        expect_fixed(BUG, live_stack.frequency(first.kb_id, name) == 1,
                     f"the retried learn counted the pattern {live_stack.frequency(first.kb_id, name)} times")
    finally:
        for w in workers.values():
            w.close()
