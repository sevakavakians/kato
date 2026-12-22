"""Backlog item 122 (DECISION-101): a stalled ClickHouse holds only its own request.

The learn, the observe path's read of the node configuration and GET
/pattern's reads ran on the worker's event loop. With ClickHouse stalled, the
worker's every other request waited for the stalled call, /health included:
measured, 14.5 s. They run in threads now. Each test pauses ClickHouse, starts
one request on a worker and asks /health on the same worker while it waits.
"""

import threading
import time

import pytest
from fixtures.livestack import expect_fixed, kb_id_for, new_node, pin_two_to_one_worker

pytestmark = [pytest.mark.live, pytest.mark.bug("LOOP-122")]

# /health must answer while the other request waits; a second is generous.
HEALTH_WITHIN = 1.0


def _body(strings):
    return {"strings": strings, "vectors": [], "emotives": {}}


def _session(conn, node: str) -> str:
    resp = conn.request("POST", "/sessions", json={"node_id": node})
    resp.raise_for_status()
    return resp.json()["session_id"]


def _observe(conn, sid: str, *events) -> None:
    for event in events:
        conn.request("POST", f"/sessions/{sid}/observe", json=_body(event)).raise_for_status()


def _learned(conn, node: str) -> str:
    sid = _session(conn, node)
    _observe(conn, sid, ["a"], ["b"])
    resp = conn.request("POST", f"/sessions/{sid}/learn")
    resp.raise_for_status()
    return resp.json()["pattern_name"]


def _health_while_stalled(faults, waiting, asking, method: str, path: str, **kwargs) -> tuple:
    """Send `method path` on `waiting` with ClickHouse paused; time /health on `asking`.

    Returns (/health status, its seconds, the stalled request's status or the
    error it raised). The pause ends once /health has answered.
    """
    out: dict = {}

    def stalled():
        try:
            out["stalled"] = waiting.request(method, path, **kwargs).status_code
        except Exception as error:  # the client may time out while ClickHouse is paused
            out["stalled"] = type(error).__name__

    with faults.paused("clickhouse"):
        thread = threading.Thread(target=stalled)
        thread.start()
        time.sleep(0.5)  # the request is waiting on ClickHouse now
        started = time.monotonic()
        health = asking.request("GET", "/health")
        seconds = time.monotonic() - started
    thread.join(timeout=90)
    return health.status_code, seconds, out.get("stalled")


def _check(name: str, status: int, seconds: float, stalled) -> None:
    expect_fixed("LOOP-122", status == 200 and seconds < HEALTH_WITHIN,
                 f"/health on the worker whose {name} waited on a stalled ClickHouse answered "
                 f"{status} after {seconds:.1f} s (the {name} answered {stalled})")


def _pinned(live_stack):
    return pin_two_to_one_worker(live_stack.base_url)


def test_a_stalled_observe_does_not_hold_the_worker(live_stack, faults):
    waiting, asking = _pinned(live_stack)
    try:
        sid = _session(waiting, new_node("test_loop122"))
        result = _health_while_stalled(faults, waiting, asking, "POST", f"/sessions/{sid}/observe",
                                       json=_body(["x"]))
    finally:
        waiting.close()
        asking.close()
    _check("observe", *result)


def test_a_stalled_learn_does_not_hold_the_worker(live_stack, faults):
    waiting, asking = _pinned(live_stack)
    try:
        sid = _session(waiting, new_node("test_loop122"))
        _observe(waiting, sid, ["l1"], ["l2"])
        result = _health_while_stalled(faults, waiting, asking, "POST", f"/sessions/{sid}/learn")
    finally:
        waiting.close()
        asking.close()
    _check("learn", *result)


def test_a_stalled_get_pattern_does_not_hold_the_worker(live_stack, faults):
    waiting, asking = _pinned(live_stack)
    try:
        node = new_node("test_loop122")
        name = _learned(waiting, node)
        result = _health_while_stalled(faults, waiting, asking, "GET", f"/pattern/{name}",
                                       headers={"x-node-id": node})
    finally:
        waiting.close()
        asking.close()
    _check("GET /pattern", *result)


def test_a_stalled_pattern_count_does_not_hold_the_worker(live_stack, faults):
    waiting, asking = _pinned(live_stack)
    try:
        node = new_node("test_loop122")
        _learned(waiting, node)
        result = _health_while_stalled(faults, waiting, asking, "GET", "/patterns/count",
                                       headers={"x-node-id": node})
    finally:
        waiting.close()
        asking.close()
    _check("GET /patterns/count", *result)


def _connections_to_one_worker(base_url: str, n: int, attempts: int = 400) -> list:
    """`n` keep-alive connections all served by one worker."""
    from fixtures.livestack import _open_pinned
    by_pid: dict = {}
    try:
        for _ in range(attempts):
            conn = _open_pinned(base_url)
            by_pid.setdefault(conn.pid, []).append(conn)
            if len(by_pid[conn.pid]) == n:
                return by_pid.pop(conn.pid)
        raise RuntimeError(f"no {n} connections reached one worker in {attempts} attempts")
    finally:
        for conns in by_pid.values():
            for conn in conns:
                conn.close()


def test_concurrent_learns_on_one_worker_each_store_their_pattern(live_stack):
    """Guard: learns now run concurrently on a worker; none loses or doubles a row."""
    conns = _connections_to_one_worker(live_stack.base_url, 6)
    node = new_node("test_loop122")
    names: dict = {}
    try:
        sids = []
        for i, conn in enumerate(conns):
            sid = _session(conn, node)
            _observe(conn, sid, [f"c{i}"], [f"d{i}"])
            sids.append(sid)

        def learn(conn, sid):
            names[sid] = conn.request("POST", f"/sessions/{sid}/learn").json()["pattern_name"]

        threads = [threading.Thread(target=learn, args=pair) for pair in zip(conns, sids, strict=True)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=120)
    finally:
        for conn in conns:
            conn.close()
    assert len(set(names.values())) == len(sids), names

    live_stack.flush_async_inserts()
    kb = kb_id_for(node)
    counts = {name: live_stack.count("patterns_data", kb, name.removeprefix("PTRN|"))
              for name in names.values()}
    assert all(n == 1 for n in counts.values()), f"each learned pattern must have one row: {counts}"
    assert live_stack.count("patterns_data", kb) == len(sids)
