"""B21: a new WebSocket client receives its state snapshot before any event.

The connection was registered for broadcasts before its snapshot was sent, and
building the snapshot awaits Redis; an event broadcast meanwhile reached the
client first.
"""

import asyncio
import json
import threading

import pytest
import requests
import websockets
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B21")]


def _churn_sessions(base_url: str, stop: threading.Event) -> None:
    http = requests.Session()
    node = new_node("test_b21")
    while not stop.is_set():
        try:
            sid = http.post(f"{base_url}/sessions", json={"node_id": node}, timeout=10).json()["session_id"]
            http.delete(f"{base_url}/sessions/{sid}", timeout=10)
        except requests.exceptions.RequestException:
            pass


async def _first_messages(ws_url: str, n: int) -> list[str]:
    firsts = []
    for _ in range(n):
        async with websockets.connect(ws_url) as ws:
            firsts.append(json.loads(await asyncio.wait_for(ws.recv(), timeout=10))["event_type"])
    return firsts


def test_the_snapshot_comes_first_while_events_are_flowing(live_stack):
    stop = threading.Event()
    churners = [threading.Thread(target=_churn_sessions, args=(live_stack.base_url, stop), daemon=True)
                for _ in range(6)]
    for t in churners:
        t.start()
    try:
        ws_url = live_stack.base_url.replace("http://", "ws://") + "/ws/events"
        firsts = asyncio.run(_first_messages(ws_url, 150))
    finally:
        stop.set()
        for t in churners:
            t.join(timeout=15)
    wrong = [f for f in firsts if f != "state.snapshot"]
    expect_fixed("B21", not wrong,
                 f"{len(wrong)} of {len(firsts)} new clients got an event before their snapshot: "
                 f"{sorted(set(wrong))}")
