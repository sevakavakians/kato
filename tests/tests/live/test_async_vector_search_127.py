"""Backlog item 127 (DECISION-107): a stalled Qdrant holds only the observe waiting for it.

An observe with vectors asked Qdrant for the node's dimension and the nearest
vectors through synchronous wrappers on the worker's event loop, so a stalled
Qdrant held every request of the worker, /health included. The vector step is
async end to end now. The test pauses Qdrant, starts an observe with a vector
on a worker and asks /health on the same worker while it waits.
"""

import threading
import time

import pytest
from fixtures.livestack import expect_fixed, new_node, pin_two_to_one_worker

pytestmark = [pytest.mark.live, pytest.mark.bug("AVEC-127")]

HEALTH_WITHIN = 1.0


def _session(conn, node: str) -> str:
    resp = conn.request("POST", "/sessions", json={"node_id": node})
    resp.raise_for_status()
    return resp.json()["session_id"]


def test_a_stalled_vector_search_does_not_hold_the_worker(live_stack, faults):
    waiting, asking = pin_two_to_one_worker(live_stack.base_url)
    out: dict = {}
    try:
        node = new_node("test_avec127")
        sid = _session(waiting, node)
        # A first vector on the node, so the observe under test searches a collection.
        waiting.request("POST", f"/sessions/{sid}/observe",
                        json={"strings": ["a"], "vectors": [[0.1, 0.2, 0.3]], "emotives": {}}).raise_for_status()
        waiting.request("POST", f"/sessions/{sid}/learn").raise_for_status()

        def observe():
            try:
                out["observe"] = waiting.request(
                    "POST", f"/sessions/{sid}/observe",
                    json={"strings": ["b"], "vectors": [[0.3, 0.2, 0.1]], "emotives": {}}).status_code
            except Exception as error:
                out["observe"] = type(error).__name__

        with faults.paused("qdrant"):
            thread = threading.Thread(target=observe)
            thread.start()
            time.sleep(0.5)  # the observe is waiting on Qdrant now
            started = time.monotonic()
            health = asking.request("GET", "/health")
            seconds = time.monotonic() - started
        thread.join(timeout=90)
    finally:
        waiting.close()
        asking.close()
    expect_fixed("AVEC-127", health.status_code == 200 and seconds < HEALTH_WITHIN,
                 f"/health on the worker whose observe waited on a stalled Qdrant answered "
                 f"{health.status_code} after {seconds:.1f} s (the observe answered {out.get('observe')})")


def test_an_observe_with_vectors_still_names_its_neighbours(live_stack):
    """Guard: the awaited search finds the node's learned vector, as the sync one did."""
    s = live_stack.session(new_node("test_avec127"))
    try:
        assert s.observe(["a"], vectors=[[0.5, 0.25, 0.125]]).status_code == 200
        learned_vector = [sym for sym in s.stm().json()["stm"][0] if sym.startswith("VCTR|")][0]
        assert s.observe(["b"]).status_code == 200
        assert s.learn().status_code == 200
        assert s.observe(["c"], vectors=[[0.5, 0.25, 0.126]]).status_code == 200
        event = s.stm().json()["stm"][-1]
        vctr = sorted(sym for sym in event if sym.startswith("VCTR|"))
        assert learned_vector in vctr and len(vctr) == 2, \
            f"a vector next to the learned one must name it as a neighbour, and itself: {event}"
    finally:
        s.delete()
