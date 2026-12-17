"""
Integration Tests for WebSocket Event Notifications

Tests the real-time event streaming functionality per KATO_WEBSOCKET_REQUIREMENTS.md.
These tests verify:
- WebSocket connection lifecycle
- Heartbeat/ping-pong mechanism
- Disconnect cleanup

Event delivery (session.created / session.destroyed reaching every connected
client) depends on which uvicorn worker holds the connection versus which one
serves the HTTP request, so it is covered per worker count in
test_worker_topology.py rather than against the shared service here.
"""

import asyncio
import json
import logging
import time
import uuid

import pytest
import requests
import websockets

logger = logging.getLogger(__name__)

# KATO service URL for testing - use environment variable or default
import os

KATO_BASE_URL = os.environ.get("KATO_BASE_URL", "http://localhost:8000")
KATO_WS_URL = KATO_BASE_URL.replace("http://", "ws://").replace("https://", "wss://")

# How long the server has to answer a ping.
PONG_TIMEOUT_S = 5.0


def _event_type(message):
    """The event_type of a broadcast event message, or None for anything else."""
    try:
        event = json.loads(message)
    except (TypeError, ValueError):
        return None
    return event.get("event_type") if isinstance(event, dict) else None


async def _recv_until_pong(websocket, timeout=PONG_TIMEOUT_S):
    """Read until "pong" and return the types of the events read before it.

    The server sends every client the events of the whole service, so one
    can arrive between "ping" and "pong". Events are skipped; any other
    message, or no pong within `timeout` seconds, fails the test.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    skipped = []
    while True:
        try:
            message = await asyncio.wait_for(websocket.recv(), max(deadline - loop.time(), 0))
        except asyncio.TimeoutError:
            message = None  # fail below, outside the except, for a clean report
        if message is None:
            pytest.fail(f"no pong within {timeout}s of ping; events received meanwhile: {skipped}")
        if message == "pong":
            return skipped
        event_type = _event_type(message)
        if event_type is None:
            pytest.fail(f"unexpected reply to ping: {message!r}")
        skipped.append(event_type)


@pytest.mark.asyncio
class TestWebSocketEvents:
    """Test WebSocket event streaming functionality"""

    async def test_websocket_connection(self):
        """Test basic WebSocket connection and initial state snapshot"""
        async with websockets.connect(f"{KATO_WS_URL}/ws/events") as websocket:
            # Should receive initial state snapshot
            data = await websocket.recv()
            event = json.loads(data)

            assert event["event_type"] == "state.snapshot"
            assert "timestamp" in event
            assert "data" in event
            assert "active_sessions" in event["data"]
            assert "system_status" in event["data"]
            assert event["data"]["system_status"] == "healthy"

            logger.info(f"Initial state: {event}")

    async def test_websocket_ping_pong(self):
        """Ping gets pong, with broadcast events arriving in between.

        Every client receives the service's events (session.created and the
        like, from any test), so the reply to ping need not be the next
        message. The test creates a session of its own first, so an event
        normally comes before the pong on every run, not only when parallel
        tests collide. Delivery of that event is not asserted here; see
        test_worker_topology.py.
        """
        node_id = f"test_websocket_ping_pong_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        async with websockets.connect(f"{KATO_WS_URL}/ws/events") as websocket:
            # Receive initial state
            await websocket.recv()

            response = await asyncio.to_thread(
                requests.post, f"{KATO_BASE_URL}/sessions",
                json={"node_id": node_id, "ttl_seconds": 60}, timeout=30)
            assert response.status_code == 200, response.text
            session_id = response.json()["session_id"]
            try:
                # Let session.created reach this connection ahead of the ping.
                await asyncio.sleep(0.2)
                await websocket.send("ping")
                skipped = await _recv_until_pong(websocket)
            finally:
                await asyncio.to_thread(
                    requests.delete, f"{KATO_BASE_URL}/sessions/{session_id}", timeout=30)

            logger.info("Ping-pong successful; events before the pong: %s", skipped)

    async def test_websocket_disconnect_cleanup(self):
        """Test that disconnected clients are properly cleaned up"""
        # Connect and immediately disconnect
        async with websockets.connect(f"{KATO_WS_URL}/ws/events") as websocket:
            # Receive initial state
            await websocket.recv()
            # Connection will be closed when exiting context

        # Wait a bit for cleanup
        await asyncio.sleep(0.5)

        # Create a session - should not error even though client disconnected
        response = requests.post(f"{KATO_BASE_URL}/sessions", json={
            "node_id": "test_disconnect",
            "config": {},
            "metadata": {},
            "ttl_seconds": 60
        })
        assert response.status_code == 200
        session_id = response.json()["session_id"]

        logger.info("✅ Session creation succeeded after client disconnect")

        # Cleanup
        requests.delete(f"{KATO_BASE_URL}/sessions/{session_id}")

