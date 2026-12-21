"""Backlog item 92 (DECISION-091): a prediction's drain never holds its worker.

The first prediction a worker serves on a node after a learn there drains
ClickHouse's async insert queue (ClickHouseWriter.ensure_visible), so the new
pattern is queryable. The drain ran on the event loop: with ClickHouse stalled,
the worker's every other request, /health included, waited for the client's
timeout. And that timeout was taken for a refused privilege, which switched
the drain off for the rest of the worker's life, so its predictions could miss
patterns learned a moment before, and told the operator to grant a privilege
the user already had. The drain now runs on the prediction's thread, gives up
after DRAIN_TIMEOUT_SECONDS with a 503, and only a real privilege refusal
switches it off.

(A learn today returns only once its metadata row is queryable, which in
practice covers its pattern row too, so the missed predictions are hard to
provoke; the false refusal is what the stall shows.)
"""

import threading
import time

import pytest
from fixtures.livestack import expect_fixed, new_node, pin_two_to_one_worker

pytestmark = [pytest.mark.live, pytest.mark.bug("DRAIN-92")]

REFUSED = "SYSTEM FLUSH ASYNC INSERT QUEUE was refused"


def _body(strings):
    return {"strings": strings, "vectors": [], "emotives": {}}


def _session(conn, node: str) -> str:
    resp = conn.request("POST", "/sessions", json={"node_id": node})
    resp.raise_for_status()
    return resp.json()["session_id"]


def _learn(conn, node: str, events) -> None:
    sid = _session(conn, node)
    for event in events:
        conn.request("POST", f"/sessions/{sid}/observe", json=_body(event)).raise_for_status()
    conn.request("POST", f"/sessions/{sid}/learn").raise_for_status()


def _reader_due_a_drain(conn) -> str:
    """A session whose next prediction must drain: its node learned after its last one."""
    node = new_node("test_drain92")
    _learn(conn, node, (["a"], ["b"]))
    reader = _session(conn, node)
    conn.request("POST", f"/sessions/{reader}/observe", json=_body(["a"])).raise_for_status()
    _learn(conn, node, (["x"], ["y"]))  # bumps the node's stats_version again
    return reader


def _stalled_prediction(faults, predicting, asking, reader, gave_up=None) -> dict:
    """Predict on `predicting` with ClickHouse paused; ask /health on the same worker.

    The pause lasts until the prediction ends, or `gave_up()` says the drain
    stopped waiting (at most 40 s): long enough for a drain to time out
    whatever its timeout, so its timeout path runs.
    """
    out: dict = {}

    def predict():
        started = time.monotonic()
        resp = predicting.request("GET", f"/sessions/{reader}/predictions")
        out["prediction"] = (resp, time.monotonic() - started)

    with faults.paused("clickhouse"):
        thread = threading.Thread(target=predict)
        thread.start()
        time.sleep(0.5)  # the prediction is draining now
        started = time.monotonic()
        health = asking.request("GET", "/health")
        out["health"] = (health.status_code, time.monotonic() - started)
        deadline = time.monotonic() + 40
        while thread.is_alive() and time.monotonic() < deadline and not (gave_up and gave_up()):
            time.sleep(0.5)
    thread.join(timeout=60)
    return out


def test_a_stalled_drain_does_not_hold_the_worker(live_stack, faults, kato_logs):
    mark = kato_logs.mark()
    predicting, asking = pin_two_to_one_worker(live_stack.base_url)
    try:
        reader = _reader_due_a_drain(predicting)
        out = _stalled_prediction(faults, predicting, asking, reader,
                                  gave_up=lambda: REFUSED in kato_logs.since(mark))
    finally:
        predicting.close()
        asking.close()

    problems = []
    status, seconds = out["health"]
    if not (status == 200 and seconds < 1.0):
        problems.append(f"/health on the worker whose prediction was draining a stalled ClickHouse "
                        f"answered {status} after {seconds:.1f} s")
    resp, took = out["prediction"]
    err = resp.json().get("error", {}) if resp.status_code != 200 else {}
    if not (resp.status_code == 503 and err.get("code") == "STORAGE_ERROR"
            and err.get("context", {}).get("storage_type") == "clickhouse" and took < 6.0):
        problems.append(f"the prediction whose drain stalled answered {resp.status_code} after "
                        f"{took:.1f} s")
    refused = [line for line in kato_logs.since(mark).splitlines() if REFUSED in line]
    if refused:
        problems.append("the stalled drain was taken for a refused privilege, switching the "
                        f"worker's drain off: {refused[0][-260:]}")
    expect_fixed("DRAIN-92", not problems, "; ".join(problems))


def test_after_a_stall_the_worker_still_predicts_new_learns(live_stack, faults):
    """Guard: the worker whose drain stalled serves predictions as before."""
    predicting, asking = pin_two_to_one_worker(live_stack.base_url)
    try:
        _stalled_prediction(faults, predicting, asking, _reader_due_a_drain(predicting))
        for i in range(3):
            node = new_node("test_drain92")
            _learn(predicting, node, ([f"m{i}"], [f"n{i}"]))
            reader = _session(predicting, node)
            predicting.request("POST", f"/sessions/{reader}/observe", json=_body([f"m{i}"])).raise_for_status()
            resp = predicting.request("GET", f"/sessions/{reader}/predictions")
            assert resp.status_code == 200, resp.text[:300]
            assert [[f"n{i}"]] in [p.get("future") for p in resp.json().get("predictions", [])], resp.text[:300]
    finally:
        predicting.close()
        asking.close()


def test_a_pattern_is_predicted_straight_after_its_learn(live_stack):
    predicting, asking = pin_two_to_one_worker(live_stack.base_url)
    try:
        node = new_node("test_drain92")
        _learn(predicting, node, (["p"], ["q"]))
        reader = _session(asking, node)
        asking.request("POST", f"/sessions/{reader}/observe", json=_body(["p"])).raise_for_status()
        resp = asking.request("GET", f"/sessions/{reader}/predictions")
        resp.raise_for_status()
        assert [["q"]] in [p.get("future") for p in resp.json().get("predictions", [])], resp.text[:300]
    finally:
        predicting.close()
        asking.close()
