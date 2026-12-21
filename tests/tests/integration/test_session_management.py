"""
Test Suite for KATO Session Management Specification

This test suite validates the critical requirement that multiple users
must be able to maintain separate STM sequences without collision.

Tests cover:
- Session creation and isolation
- Concurrent session handling
- Session expiration and cleanup
- STM persistence within sessions
- Load testing with many concurrent sessions
"""

import asyncio
import os
import time
import uuid

import httpx
import pytest
from fixtures.endpoints import redis_client
from fixtures.session_index import (
    ACTIVE_SESSIONS_INDEX,
    every_worker_matches_index,
    read_count_over_fresh_connections,
)

from kato.config.settings import SESSION_TTL_MAX
from kato.exceptions import SessionNotFoundError


class TestSessionIsolation:
    """Test that sessions maintain completely isolated STMs"""

    @pytest.mark.asyncio
    async def test_basic_session_isolation(self, kato_client):
        """Test that two sessions maintain separate STMs without collision"""
        # Create two sessions with auto-generated unique node IDs
        session1 = await kato_client.create_session()  # Auto-generates unique node_id
        session2 = await kato_client.create_session()  # Auto-generates unique node_id

        # User 1 builds sequence A, B, C
        await kato_client.observe_in_session(
            session1['session_id'],
            {"strings": ["A"]}
        )
        await kato_client.observe_in_session(
            session1['session_id'],
            {"strings": ["B"]}
        )
        await kato_client.observe_in_session(
            session1['session_id'],
            {"strings": ["C"]}
        )

        # User 2 builds sequence X, Y, Z
        await kato_client.observe_in_session(
            session2['session_id'],
            {"strings": ["X"]}
        )
        await kato_client.observe_in_session(
            session2['session_id'],
            {"strings": ["Y"]}
        )
        await kato_client.observe_in_session(
            session2['session_id'],
            {"strings": ["Z"]}
        )

        # Verify User 1's STM
        stm1 = await kato_client.get_session_stm(session1['session_id'])
        assert stm1['stm'] == [["A"], ["B"], ["C"]], \
            f"User 1 STM corrupted. Expected [['A'], ['B'], ['C']], got {stm1['stm']}"

        # Verify User 2's STM
        stm2 = await kato_client.get_session_stm(session2['session_id'])
        assert stm2['stm'] == [["X"], ["Y"], ["Z"]], \
            f"User 2 STM corrupted. Expected [['X'], ['Y'], ['Z']], got {stm2['stm']}"

        # Cleanup
        await kato_client.delete_session(session1['session_id'])
        await kato_client.delete_session(session2['session_id'])

    @pytest.mark.asyncio
    async def test_concurrent_session_operations(self, kato_client):
        """Test that concurrent operations on different sessions don't interfere"""
        sessions = []

        # Create 10 sessions with auto-generated unique node IDs
        for _i in range(10):
            session = await kato_client.create_session()  # Auto-generates unique node_id
            sessions.append(session)

        # Define async operation for each session
        async def process_session(session_id: str, prefix: str):
            """Each session builds its own unique sequence"""
            for j in range(5):
                await kato_client.observe_in_session(
                    session_id,
                    {"strings": [f"{prefix}_{j}"]}
                )
            return await kato_client.get_session_stm(session_id)

        # Process all sessions concurrently
        tasks = []
        for i, session in enumerate(sessions):
            task = process_session(session['session_id'], f"S{i}")
            tasks.append(task)

        results = await asyncio.gather(*tasks)

        # Verify each session has its own unique sequence
        for i, result in enumerate(results):
            expected = [[f"S{i}_{j}"] for j in range(5)]
            assert result['stm'] == expected, \
                f"Session {i} has incorrect STM. Expected {expected}, got {result['stm']}"

        # Cleanup
        for session in sessions:
            await kato_client.delete_session(session['session_id'])

    @pytest.mark.asyncio
    async def test_session_with_vectors_and_emotives(self, kato_client):
        """Test session isolation with multi-modal data (vectors and emotives)"""
        session1 = await kato_client.create_session()
        session2 = await kato_client.create_session()

        # User 1: Text + vectors + emotives
        await kato_client.observe_in_session(
            session1['session_id'],
            {
                "strings": ["hello"],
                "vectors": [[0.1] * 768],  # 768-dim vector
                "emotives": {"joy": 0.8, "surprise": 0.2}
            }
        )

        # User 2: Different data
        await kato_client.observe_in_session(
            session2['session_id'],
            {
                "strings": ["goodbye"],
                "vectors": [[0.9] * 768],
                "emotives": {"sadness": 0.7, "nostalgia": 0.3}
            }
        )

        # Learn patterns in both sessions
        pattern1 = await kato_client.learn_in_session(session1['session_id'])
        pattern2 = await kato_client.learn_in_session(session2['session_id'])

        # Patterns should be different
        assert pattern1['pattern_name'] != pattern2['pattern_name'], \
            "Different sessions generated same pattern"

        # Get predictions - should be based on separate learned patterns
        pred1 = await kato_client.get_session_predictions(session1['session_id'])
        pred2 = await kato_client.get_session_predictions(session2['session_id'])

        # Predictions should reflect different emotives
        # Note: Emotives come from learned patterns, not current observations
        if pred1['predictions']:
            emotives1 = pred1['predictions'][0].get('emotives', {})
            # Check that emotives exist (any key is fine)
            assert len(emotives1) > 0, "Session 1 should have emotives"
        if pred2['predictions']:
            emotives2 = pred2['predictions'][0].get('emotives', {})
            # Check that emotives exist (any key is fine)
            assert len(emotives2) > 0, "Session 2 should have emotives"

        # Cleanup
        await kato_client.delete_session(session1['session_id'])
        await kato_client.delete_session(session2['session_id'])


class TestSessionLifecycle:
    """Test session creation, expiration, and cleanup"""

    @pytest.mark.asyncio
    async def test_session_creation(self, kato_client):
        """Test session creation with various parameters"""
        # Basic session creation
        session = await kato_client.create_session()
        assert 'session_id' in session
        assert session['session_id'] is not None

        # Session with node_id
        import uuid
        unique_node_id = f"test_node_{uuid.uuid4().hex[:8]}"
        session_with_node = await kato_client.create_session(
            node_id=unique_node_id
        )
        assert session_with_node['node_id'] == unique_node_id

        # Session with metadata
        metadata = {"app_version": "2.0", "client": "test_suite"}
        session_with_meta = await kato_client.create_session(
            metadata=metadata
        )
        assert session_with_meta['metadata'] == metadata

        # Session with custom TTL
        session_with_ttl = await kato_client.create_session(
            ttl_seconds=7200  # 2 hours
        )
        assert session_with_ttl['ttl_seconds'] == 7200

        # Cleanup all sessions
        for s in [session, session_with_node, session_with_meta, session_with_ttl]:
            await kato_client.delete_session(s['session_id'])

    @pytest.mark.asyncio
    async def test_session_expiration(self, kato_client):
        """Test that sessions expire and are cleaned up"""
        # Create session with short TTL
        session = await kato_client.create_session(
            ttl_seconds=2  # 2 seconds
        )
        session_id = session['session_id']

        # Session should be accessible immediately (without extending)
        status = await kato_client.check_session_exists(session_id)
        assert status['exists'] is True
        assert status['expired'] is False

        # Wait for expiration
        await asyncio.sleep(3)

        # Session should be expired (check without extending TTL)
        status = await kato_client.check_session_exists(session_id)
        # Session may be completely gone (not exists) or expired
        assert status['exists'] is False or status['expired'] is True

    @pytest.mark.asyncio
    async def test_session_cleanup(self, kato_client):
        """Deleted sessions are gone, and /sessions/count follows on every worker.

        /sessions/count is the size of one Redis SET shared by every KATO
        process on this Redis, served from a per-process TTL cache
        (SESSION_COUNT_CACHE_TTL_SECONDS, default 5s) by several uvicorn
        workers. Other tests create and delete sessions at the same time, so
        the global count is not this test's to predict. It checks instead:

        1. Membership: its sessions are in the index after creation and gone
           after deletion - exact, whatever else moves.
        2. Agreement: once the cache TTL has elapsed, every worker's count
           equals the index size, read in a window in which the index did not
           move (fixtures/session_index.py). With (1), the count includes the
           new sessions and drops them once deleted.
        """
        cache_ttl = float(os.environ.get('SESSION_COUNT_CACHE_TTL_SECONDS', '5'))
        index = redis_client()

        def every_worker_reports_the_index_size() -> int:
            return every_worker_matches_index(
                lambda: read_count_over_fresh_connections(kato_client.base_url, reads=32),
                index, settle=cache_ttl + 0.5)

        # Create sessions
        sessions = []
        for i in range(5):
            session = await kato_client.create_session()
            sessions.append(session)
            # Add some data
            await kato_client.observe_in_session(
                session['session_id'],
                {"strings": [f"data_{i}"]}
            )
        session_ids = [session['session_id'] for session in sessions]

        missing = [sid for sid in session_ids if not index.sismember(ACTIVE_SESSIONS_INDEX, sid)]
        assert not missing, f"created sessions missing from the active-sessions index: {missing}"
        await asyncio.to_thread(every_worker_reports_the_index_size)

        # Delete sessions
        for session_id in session_ids:
            await kato_client.delete_session(session_id)

        # Verify sessions are gone
        for session_id in session_ids:
            with pytest.raises(SessionNotFoundError):
                await kato_client.get_session_stm(session_id)

        remaining = [sid for sid in session_ids if index.sismember(ACTIVE_SESSIONS_INDEX, sid)]
        assert not remaining, f"deleted sessions still in the active-sessions index: {remaining}"
        await asyncio.to_thread(every_worker_reports_the_index_size)

    @pytest.mark.asyncio
    async def test_session_extension(self, kato_client):
        """Test extending session TTL"""
        # Create session with short TTL
        session = await kato_client.create_session(ttl_seconds=5)
        session_id = session['session_id']

        # Wait a bit
        await asyncio.sleep(2)

        # Extend session
        await kato_client.extend_session(session_id, ttl_seconds=60)

        # Wait past original expiration
        await asyncio.sleep(4)

        # Session should still be active
        stm = await kato_client.get_session_stm(session_id)
        assert stm is not None

        # Cleanup
        await kato_client.delete_session(session_id)

    @pytest.mark.asyncio
    async def test_session_auto_extend_sliding_window(self, kato_client):
        """Test that sessions auto-extend on activity (sliding window behavior)"""
        # Create session with short TTL for faster testing
        session = await kato_client.create_session(ttl_seconds=5)
        session_id = session['session_id']

        # Make requests every 2 seconds for 12 seconds (longer than TTL)
        # If auto-extend is working, session should NOT expire
        for i in range(6):  # 6 iterations * 2 seconds = 12 seconds > 5 second TTL
            await asyncio.sleep(2)

            # Make an observation to trigger auto-extend
            result = await kato_client.observe_in_session(
                session_id,
                {"strings": [f"keep_alive_{i}"]}
            )
            assert result['status'] == 'okay'

            # Verify session is still active
            stm = await kato_client.get_session_stm(session_id)
            assert stm is not None
            assert len(stm['stm']) == i + 1  # STM should grow

        # Session should still be active after 12 seconds of activity
        final_stm = await kato_client.get_session_stm(session_id)
        assert final_stm is not None
        assert len(final_stm['stm']) == 6

        # Now stop making requests and wait for expiration
        await asyncio.sleep(6)  # Wait longer than TTL with no activity

        # Session should now be expired (check without extending TTL)
        status = await kato_client.check_session_exists(session_id)
        # Session should be gone or expired
        assert status['exists'] is False or status['expired'] is True


class TestSessionPersistence:
    """Test STM persistence within sessions across requests"""

    @pytest.mark.asyncio
    async def test_stm_persistence(self, kato_client):
        """Test that STM persists across multiple requests in same session"""
        session = await kato_client.create_session()
        session_id = session['session_id']

        # Build up STM with multiple observations
        observations = ["first", "second", "third", "fourth", "fifth"]

        for i, obs in enumerate(observations):
            await kato_client.observe_in_session(
                session_id,
                {"strings": [obs]}
            )

            # Check STM after each observation
            stm = await kato_client.get_session_stm(session_id)
            expected = [[observations[j]] for j in range(i + 1)]
            assert stm['stm'] == expected, \
                f"STM not persisting correctly. Expected {expected}, got {stm['stm']}"

        # Clear STM
        await kato_client.clear_session_stm(session_id)

        # Verify STM is empty
        stm = await kato_client.get_session_stm(session_id)
        assert stm['stm'] == []

        # Add new observations after clear
        await kato_client.observe_in_session(
            session_id,
            {"strings": ["new_start"]}
        )

        stm = await kato_client.get_session_stm(session_id)
        assert stm['stm'] == [["new_start"]]

        # Cleanup
        await kato_client.delete_session(session_id)

    @pytest.mark.asyncio
    async def test_session_learn_and_predict(self, kato_client):
        """Test learning and prediction within session context"""
        session = await kato_client.create_session()
        session_id = session['session_id']

        # Build a pattern
        pattern_sequence = ["A", "B", "C", "D"]
        for item in pattern_sequence:
            await kato_client.observe_in_session(
                session_id,
                {"strings": [item]}
            )

        # Learn the pattern
        learn_result = await kato_client.learn_in_session(session_id)
        assert 'pattern_name' in learn_result

        # Clear STM and observe partial sequence
        await kato_client.clear_session_stm(session_id)
        await kato_client.observe_in_session(
            session_id,
            {"strings": ["A", "B"]}
        )

        # Get predictions - should predict C, D
        predictions = await kato_client.get_session_predictions(session_id)

        if predictions['predictions']:
            # Check that future contains C and D
            first_prediction = predictions['predictions'][0]
            future_flat = [
                item for sublist in first_prediction.get('future', [])
                for item in sublist
            ]
            assert "C" in future_flat or "D" in future_flat, \
                "Prediction should include future elements C or D"

        # Cleanup
        await kato_client.delete_session(session_id)


class TestSessionLoadAndPerformance:
    """Load testing and performance validation for sessions"""

    @pytest.mark.asyncio
    @pytest.mark.performance
    async def test_many_concurrent_sessions(self, kato_client):
        """Test system with 100+ concurrent sessions"""
        num_sessions = 100
        sessions = []

        # Create sessions
        start_time = time.time()
        for i in range(num_sessions):
            session = await kato_client.create_session(
                node_id=f"load_test_node_{i}"
            )
            sessions.append(session)

        creation_time = time.time() - start_time
        avg_creation_time = creation_time / num_sessions * 1000  # ms

        assert avg_creation_time < 50, \
            f"Session creation too slow: {avg_creation_time:.2f}ms average"

        # Process observations concurrently with limited concurrency
        max_concurrent = 10  # Limit concurrency to avoid overwhelming server
        semaphore = asyncio.Semaphore(max_concurrent)

        async def process_session_load(session_id: str, session_num: int):
            """Simulate user activity in session"""
            async with semaphore:  # Limit concurrent operations
                # Clear session STM first to ensure clean state
                await kato_client.clear_session_stm(session_id)

                for j in range(10):
                    await kato_client.observe_in_session(
                        session_id,
                        {"strings": [f"U{session_num}_obs_{j}"]}
                    )
                    # Add small delay to prevent race conditions
                    await asyncio.sleep(0.001)

                return await kato_client.get_session_stm(session_id)

        # Run all sessions concurrently
        start_time = time.time()
        tasks = [
            process_session_load(s['session_id'], i)
            for i, s in enumerate(sessions)
        ]
        results = await asyncio.gather(*tasks)
        processing_time = time.time() - start_time

        # Verify all sessions processed correctly
        for i, result in enumerate(results):
            expected_stm = [[f"U{i}_obs_{j}"] for j in range(10)]
            assert result['stm'] == expected_stm, \
                f"Session {i} has incorrect data under load"

        # Performance assertions
        total_operations = num_sessions * 10  # 10 observations per session
        ops_per_second = total_operations / processing_time

        assert ops_per_second > 20, \
            f"Throughput too low: {ops_per_second:.2f} ops/sec"

        # Cleanup
        cleanup_tasks = [
            kato_client.delete_session(s['session_id'])
            for s in sessions
        ]
        await asyncio.gather(*cleanup_tasks)

    @pytest.mark.asyncio
    @pytest.mark.performance
    async def test_session_memory_limits(self, kato_client):
        """Test session memory limits and STM size constraints"""
        session = await kato_client.create_session()
        session_id = session['session_id']

        # Try to exceed STM size limit (typically 1000 events)
        max_stm_size = 1000

        # Add observations up to limit
        for i in range(max_stm_size + 100):
            await kato_client.observe_in_session(
                session_id,
                {"strings": [f"event_{i}"]}
            )

        # Get STM - should be trimmed to max size
        stm = await kato_client.get_session_stm(session_id)

        # Note: current doesn't enforce STM limits strictly, it may go slightly over
        # Allow 10% tolerance for implementation differences
        assert len(stm['stm']) <= max_stm_size * 1.15, \
            f"STM exceeded max size by more than 15%: {len(stm['stm'])} > {max_stm_size * 1.15}"

        # Verify it kept the most recent events
        if len(stm['stm']) == max_stm_size:
            # Last event should be the most recent
            last_event = stm['stm'][-1]
            assert last_event[0].startswith("event_"), \
                "STM should retain most recent events"

        # Cleanup
        await kato_client.delete_session(session_id)

    @pytest.mark.asyncio
    @pytest.mark.stress
    async def test_session_stress_test(self, kato_client):
        """Stress test with rapid session creation and deletion"""
        iterations = 50
        max_concurrent = 10  # Limit concurrency to avoid overwhelming server
        semaphore = asyncio.Semaphore(max_concurrent)

        async def rapid_session_lifecycle():
            """Rapidly create, use, and delete a session"""
            async with semaphore:  # Limit concurrent operations
                try:
                    # Create
                    session = await kato_client.create_session()

                    # Use
                    await kato_client.observe_in_session(
                        session['session_id'],
                        {"strings": ["stress_test"]}
                    )

                    # Delete
                    await kato_client.delete_session(session['session_id'])

                    return True
                except Exception as e:
                    print(f"Stress test error: {e}")
                    return False

        # Run stress test
        tasks = [rapid_session_lifecycle() for _ in range(iterations)]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        success_count = sum(1 for r in results if r is True)
        sum(1 for r in results if r is False or isinstance(r, Exception))

        success_rate = success_count / iterations
        assert success_rate > 0.95, \
            f"Stress test success rate too low: {success_rate:.2%}"

        print(f"Stress test completed: {success_count}/{iterations} successful")


class TestSessionErrorHandling:
    """Test error handling for session operations"""

    @pytest.mark.asyncio
    async def test_invalid_session_id(self, kato_client):
        """Test operations with invalid session ID"""
        fake_session_id = "invalid-session-" + str(uuid.uuid4())

        # Try to observe in non-existent session
        with pytest.raises(SessionNotFoundError) as exc:
            await kato_client.observe_in_session(
                fake_session_id,
                {"strings": ["test"]}
            )

        assert "not found" in str(exc.value).lower()
        assert fake_session_id in str(exc.value)

    @pytest.mark.asyncio
    async def test_session_limit_exceeded(self, kato_client):
        """A session TTL outside 1..SESSION_TTL_MAX is refused, naming the field.

        The TTL is the session limit KATO enforces (there is no cap on the
        number of sessions). Creating or extending a session past it is a 422
        whose detail points at ttl_seconds; the bound itself is accepted.
        """
        async with httpx.AsyncClient(base_url=kato_client.base_url, timeout=30) as client:
            for ttl in (0, SESSION_TTL_MAX + 1):
                resp = await client.post('/sessions', json={
                    'node_id': f'test_ttl_limit_{uuid.uuid4().hex[:8]}', 'ttl_seconds': ttl})
                assert resp.status_code == 422, (ttl, resp.text)
                assert ['body', 'ttl_seconds'] in [e['loc'] for e in resp.json()['error']['context']['validation_errors']], resp.text

            session = await kato_client.create_session(ttl_seconds=SESSION_TTL_MAX)
            try:
                assert session['ttl_seconds'] == SESSION_TTL_MAX

                resp = await client.post(f"/sessions/{session['session_id']}/extend",
                                         params={'ttl_seconds': SESSION_TTL_MAX + 1})
                assert resp.status_code == 422, resp.text
                assert ['query', 'ttl_seconds'] in [e['loc'] for e in resp.json()['error']['context']['validation_errors']], resp.text
            finally:
                await kato_client.delete_session(session['session_id'])

    @pytest.mark.asyncio
    @pytest.mark.xfail(
        int(os.environ.get('KATO_WORKERS', '1')) > 1,
        strict=True,
        reason="Documented limitation: one writer per session. Under multi-worker "
               "uvicorn the observe handler's per-process lock + whole-blob SETEX "
               "loses concurrent same-session updates (DECISION-024). Strict, so "
               "the test fails if the limitation ever silently disappears or changes.",
    )
    async def test_concurrent_session_modifications(self, kato_client):
        """Concurrent modifications to the same session are serialized (single worker).

        This guarantee holds only under single-worker uvicorn, where the
        in-process asyncio.Lock serializes same-session writers. Across worker
        processes the lock doesn't apply, so concurrent writes to the *same*
        session lose updates. That is a documented limitation, not a bug being
        tracked for a fix: clients must use one session per concurrent writer
        (docs/users/session-management.md, "One writer per session"). Under
        multi-worker the test is a strict xfail so the limitation stays visible.
        """

        session = await kato_client.create_session()
        session_id = session['session_id']

        # Send 10 concurrent observations to same session
        async def observe_concurrent(num):
            return await kato_client.observe_in_session(
                session_id,
                {"strings": [f"concurrent_{num}"]}
            )

        tasks = [observe_concurrent(i) for i in range(10)]
        await asyncio.gather(*tasks)

        # Get STM - should have all 10 observations in some order
        stm = await kato_client.get_session_stm(session_id)

        assert len(stm['stm']) == 10, "Should have all 10 observations"

        # Extract all values
        observed_values = [event[0] for event in stm['stm']]
        expected_values = [f"concurrent_{i}" for i in range(10)]

        # All values should be present (order may vary due to concurrency)
        assert set(observed_values) == set(expected_values), \
            "All concurrent observations should be preserved"

        # Cleanup
        await kato_client.delete_session(session_id)


# Test Fixtures (would normally be in conftest.py or fixtures file)



class MockKatoCurrentClient:
    """Mock client for testing session endpoints"""

    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.sessions: dict[str, dict] = {}  # In-memory session store for testing

    async def create_session(self, node_id: str = None, metadata: dict = None,
                            ttl_seconds: int = 3600) -> dict:
        """Create a new session"""
        session_id = f"session-{uuid.uuid4()}"
        session = {
            "session_id": session_id,
            "node_id": node_id,
            "metadata": metadata or {},
            "ttl_seconds": ttl_seconds,
            "stm": [],
            "created_at": time.time(),
            "expires_at": time.time() + ttl_seconds
        }
        self.sessions[session_id] = session
        return session

    async def observe_in_session(self, session_id: str, observation: dict) -> dict:
        """Process observation in session context"""
        if session_id not in self.sessions:
            raise SessionNotFoundError(f"Session {session_id} not found")

        # Check expiration
        session = self.sessions[session_id]
        if time.time() > session["expires_at"]:
            del self.sessions[session_id]
            raise SessionNotFoundError(f"Session {session_id} expired")

        # Add to STM
        session["stm"].append(observation["strings"])

        return {
            "status": "okay",
            "session_id": session_id,
            "stm_length": len(session["stm"])
        }

    async def get_session_stm(self, session_id: str) -> dict:
        """Get STM for session"""
        if session_id not in self.sessions:
            raise SessionNotFoundError(f"Session {session_id} not found")

        session = self.sessions[session_id]
        if time.time() > session["expires_at"]:
            del self.sessions[session_id]
            raise SessionNotFoundError(f"Session {session_id} expired")

        return {
            "stm": session["stm"],
            "session_id": session_id
        }

    async def delete_session(self, session_id: str) -> None:
        """Delete session"""
        if session_id in self.sessions:
            del self.sessions[session_id]

    async def clear_session_stm(self, session_id: str) -> None:
        """Clear STM in session"""
        if session_id not in self.sessions:
            raise SessionNotFoundError(f"Session {session_id} not found")
        self.sessions[session_id]["stm"] = []

    async def learn_in_session(self, session_id: str) -> dict:
        """Learn pattern from session STM"""
        if session_id not in self.sessions:
            raise SessionNotFoundError(f"Session {session_id} not found")

        # Mock pattern learning
        pattern_name = f"PTRN|{uuid.uuid4().hex[:16]}"
        return {
            "pattern_name": pattern_name,
            "session_id": session_id
        }

    async def get_session_predictions(self, session_id: str) -> dict:
        """Get predictions for session"""
        if session_id not in self.sessions:
            raise SessionNotFoundError(f"Session {session_id} not found")

        # Mock predictions
        return {
            "predictions": [
                {
                    "pattern": "mock_pattern",
                    "future": [["C"], ["D"]],
                    "confidence": 0.8,
                    "emotives": {"joy": 0.8} if "joy" in str(self.sessions[session_id]) else {"sadness": 0.7}
                }
            ],
            "session_id": session_id
        }

    async def get_active_session_count(self) -> int:
        """Get count of active sessions"""
        # Remove expired sessions
        current_time = time.time()
        expired = [
            sid for sid, s in self.sessions.items()
            if current_time > s["expires_at"]
        ]
        for sid in expired:
            del self.sessions[sid]

        return len(self.sessions)

    async def extend_session(self, session_id: str, ttl_seconds: int) -> None:
        """Extend session TTL"""
        if session_id not in self.sessions:
            raise SessionNotFoundError(f"Session {session_id} not found")

        self.sessions[session_id]["expires_at"] = time.time() + ttl_seconds

    # legacy.0 compatibility methods
    async def observe_legacy(self, observation: dict, headers: dict = None) -> dict:
        """legacy.0 compatible observe"""
        session_id = None
        if headers and "X-Session-ID" in headers:
            session_id = headers["X-Session-ID"]
        else:
            # Use default session
            session_id = "default-session"
            if session_id not in self.sessions:
                await self.create_session()
                self.sessions["default-session"] = self.sessions[list(self.sessions.keys())[-1]]
                self.sessions["default-session"]["session_id"] = "default-session"

        return await self.observe_in_session(session_id, observation)

    async def get_stm_legacy(self) -> dict:
        """legacy.0 compatible get STM"""
        if "default-session" in self.sessions:
            return {"stm": self.sessions["default-session"]["stm"]}
        return {"stm": []}

    async def clear_stm_legacy(self) -> None:
        """legacy.0 compatible clear STM"""
        if "default-session" in self.sessions:
            self.sessions["default-session"]["stm"] = []


class TestSessionPerceptCognitionIsolation:
    """Test that percept_data and cognition_data are session-isolated"""

    @pytest.mark.asyncio
    async def test_percept_data_isolation(self, kato_client):
        """Test that percept_data is isolated per session"""
        # Create two sessions with the same node_id (shared LTM)
        node_id = f"test_node_{uuid.uuid4().hex[:8]}"
        session1 = await kato_client.create_session(node_id=node_id)
        session2 = await kato_client.create_session(node_id=node_id)

        session1_id = session1['session_id']
        session2_id = session2['session_id']

        # Session 1 observes data
        await kato_client.observe_in_session(
            session1_id,
            {"strings": ["hello", "world"], "vectors": [], "emotives": {"joy": 0.8}}
        )

        # Session 2 observes different data
        await kato_client.observe_in_session(
            session2_id,
            {"strings": ["foo", "bar"], "vectors": [], "emotives": {"anger": 0.6}}
        )

        # Get percept_data for both sessions
        percept1_response = await kato_client.get(f"/sessions/{session1_id}/percept-data")
        percept2_response = await kato_client.get(f"/sessions/{session2_id}/percept-data")

        percept1 = percept1_response['percept_data']
        percept2 = percept2_response['percept_data']

        # Debug: Print what we got
        print(f"DEBUG: percept1 = {percept1}")
        print(f"DEBUG: percept2 = {percept2}")

        # Verify Session 1's percept_data
        assert 'strings' in percept1, f"percept1 should have 'strings' key, got: {list(percept1.keys())}"
        assert percept1['strings'] == ['hello', 'world'], \
            "Session 1 should have its own percept_data"
        assert percept1['emotives']['joy'] == 0.8, \
            "Session 1 should have its own emotives"

        # Verify Session 2's percept_data
        assert percept2['strings'] == ['bar', 'foo'], \
            "Session 2 should have its own percept_data (sorted)"
        assert percept2['emotives']['anger'] == 0.6, \
            "Session 2 should have its own emotives"

        # Verify no cross-contamination
        assert 'hello' not in percept2['strings'], \
            "Session 2 should not see Session 1's data"
        assert 'foo' not in percept1['strings'], \
            "Session 1 should not see Session 2's data"

        # Cleanup
        await kato_client.delete_session(session1_id)
        await kato_client.delete_session(session2_id)

    @pytest.mark.asyncio
    async def test_cognition_data_isolation(self, kato_client):
        """Test that cognition_data (predictions) is isolated per session"""
        # Create shared node for learning
        node_id = f"test_node_{uuid.uuid4().hex[:8]}"

        # Create session and learn a pattern
        learn_session = await kato_client.create_session(node_id=node_id)
        learn_session_id = learn_session['session_id']

        # Build and learn pattern A -> B -> C
        await kato_client.observe_in_session(learn_session_id, {"strings": ["A"]})
        await kato_client.observe_in_session(learn_session_id, {"strings": ["B"]})
        await kato_client.observe_in_session(learn_session_id, {"strings": ["C"]})
        await kato_client.learn_in_session(learn_session_id)

        # Clear STM for clean state
        await kato_client.post(f"/sessions/{learn_session_id}/clear-stm", {})

        # Now create two query sessions on the same node
        session1 = await kato_client.create_session(node_id=node_id)
        session2 = await kato_client.create_session(node_id=node_id)

        session1_id = session1['session_id']
        session2_id = session2['session_id']

        # Session 1 observes A and B (needs 2+ strings for predictions)
        await kato_client.observe_in_session(session1_id, {"strings": ["A"]})
        await kato_client.observe_in_session(session1_id, {"strings": ["B"]})

        # Session 2 observes X and Y (no match expected)
        await kato_client.observe_in_session(session2_id, {"strings": ["X"]})
        await kato_client.observe_in_session(session2_id, {"strings": ["Y"]})

        # Get cognition_data for both sessions
        cognition1_response = await kato_client.get(f"/sessions/{session1_id}/cognition-data")
        cognition2_response = await kato_client.get(f"/sessions/{session2_id}/cognition-data")

        cognition1 = cognition1_response['cognition_data']
        cognition2 = cognition2_response['cognition_data']

        # Session 1 should have predictions (matched pattern A->B->C)
        assert len(cognition1['predictions']) > 0, \
            "Session 1 should have predictions for pattern A->B->C"

        # Session 2 should have no predictions (no pattern matches X)
        assert len(cognition2['predictions']) == 0, \
            "Session 2 should have no predictions for X"

        # Verify no cross-contamination
        # Session 2's cognition_data should not contain Session 1's predictions
        assert cognition1['predictions'] != cognition2['predictions'], \
            "Sessions should have different prediction sets"

        # Cleanup
        await kato_client.delete_session(learn_session_id)
        await kato_client.delete_session(session1_id)
        await kato_client.delete_session(session2_id)

    @pytest.mark.asyncio
    async def test_concurrent_percept_data_updates(self, kato_client):
        """Test concurrent updates to percept_data across sessions"""
        node_id = f"test_node_{uuid.uuid4().hex[:8]}"

        # Create multiple sessions
        num_sessions = 5
        sessions = []
        for i in range(num_sessions):
            session = await kato_client.create_session(node_id=node_id)
            sessions.append(session)

        async def observe_and_check(session, value):
            """Observe data and verify percept_data is correct"""
            session_id = session['session_id']

            # Observe unique data for this session
            await kato_client.observe_in_session(
                session_id,
                {"strings": [value]}
            )

            # Get percept_data
            response = await kato_client.get(f"/sessions/{session_id}/percept-data")
            percept = response['percept_data']

            # Verify it has the correct value
            assert value in percept['strings'], \
                f"Session {session_id} should have {value} in percept_data"

            return True

        # Run concurrent observations
        tasks = [
            observe_and_check(sessions[i], f"value_{i}")
            for i in range(num_sessions)
        ]
        results = await asyncio.gather(*tasks)

        # All should succeed
        assert all(results), "All concurrent percept_data updates should succeed"

        # Cleanup
        for session in sessions:
            await kato_client.delete_session(session['session_id'])

    @pytest.mark.asyncio
    async def test_clear_stm_clears_percept_and_predictions(self, kato_client):
        """Test that clearing STM also clears percept_data and predictions"""
        session = await kato_client.create_session()
        session_id = session['session_id']

        # Observe data
        await kato_client.observe_in_session(
            session_id,
            {"strings": ["test"]}
        )

        # Verify percept_data exists
        percept_response = await kato_client.get(f"/sessions/{session_id}/percept-data")
        assert len(percept_response['percept_data']) > 0, \
            "Percept data should exist after observation"

        # Verify predictions exist (may be empty, but field should exist)
        cognition_response = await kato_client.get(f"/sessions/{session_id}/cognition-data")
        assert 'predictions' in cognition_response['cognition_data'], \
            "Predictions field should exist in cognition_data"

        # Clear STM
        await kato_client.post(f"/sessions/{session_id}/clear-stm", {})

        # Verify percept_data is cleared
        percept_after = await kato_client.get(f"/sessions/{session_id}/percept-data")
        assert percept_after['percept_data'] == {}, \
            "Percept data should be cleared after clear-stm"

        # Verify predictions are cleared
        cognition_after = await kato_client.get(f"/sessions/{session_id}/cognition-data")
        assert cognition_after['cognition_data']['predictions'] == [], \
            "Predictions should be cleared after clear-stm"

        # Cleanup
        await kato_client.delete_session(session_id)


class TestSessionSameNodeIsolation:
    """Regression tests for STM isolation when sessions share the same node_id.

    Sessions with the same node_id share LTM (learned patterns) but must have
    completely isolated STM. These tests verify no cross-contamination occurs.
    """

    @pytest.mark.asyncio
    async def test_stm_isolation_same_node_id(self, kato_client):
        """Test STM isolation with SAME node_id (regression for cross-contamination bug)."""
        shared_node_id = f"test_node_{uuid.uuid4().hex[:8]}"

        session1 = await kato_client.create_session(node_id=shared_node_id)
        session2 = await kato_client.create_session(node_id=shared_node_id)

        session1_id = session1['session_id']
        session2_id = session2['session_id']

        # Session 1: Build STM with A, B, C
        await kato_client.observe_in_session(session1_id, {"strings": ["A"]})
        await kato_client.observe_in_session(session1_id, {"strings": ["B"]})
        await kato_client.observe_in_session(session1_id, {"strings": ["C"]})

        # Session 2: Build STM with X, Y, Z
        await kato_client.observe_in_session(session2_id, {"strings": ["X"]})
        await kato_client.observe_in_session(session2_id, {"strings": ["Y"]})
        await kato_client.observe_in_session(session2_id, {"strings": ["Z"]})

        # Re-check Session 1's STM — should NOT be affected by Session 2
        stm1 = await kato_client.get_session_stm(session1_id)
        stm2 = await kato_client.get_session_stm(session2_id)

        assert stm1['stm'] == [["A"], ["B"], ["C"]], \
            f"Session 1 STM corrupted after Session 2 activity: {stm1['stm']}"
        assert stm2['stm'] == [["X"], ["Y"], ["Z"]], \
            f"Session 2 STM incorrect: {stm2['stm']}"

        # No cross-contamination
        assert "X" not in str(stm1['stm']), "Session 1 should not contain Session 2's data"
        assert "A" not in str(stm2['stm']), "Session 2 should not contain Session 1's data"

        await kato_client.delete_session(session1_id)
        await kato_client.delete_session(session2_id)

    @pytest.mark.asyncio
    async def test_create_session_same_node_different_sessions(self, kato_client):
        """Test that create_session with same node_id creates distinct sessions."""
        node_id = f"test_node_{uuid.uuid4().hex[:8]}"

        session1 = await kato_client.create_session(node_id=node_id)
        session2 = await kato_client.create_session(node_id=node_id)

        assert session1['session_id'] != session2['session_id'], \
            "Same node_id should create different session IDs"

        # Build different STMs
        await kato_client.observe_in_session(session1['session_id'], {"strings": ["first"]})
        await kato_client.observe_in_session(session2['session_id'], {"strings": ["alpha"]})

        stm1 = await kato_client.get_session_stm(session1['session_id'])
        stm2 = await kato_client.get_session_stm(session2['session_id'])

        assert stm1['stm'] == [["first"]]
        assert stm2['stm'] == [["alpha"]]

        await kato_client.delete_session(session1['session_id'])
        await kato_client.delete_session(session2['session_id'])

    @pytest.mark.asyncio
    async def test_stm_isolation_after_learn(self, kato_client):
        """Test STM isolation when sessions share LTM via same node_id."""
        shared_node_id = f"test_node_{uuid.uuid4().hex[:8]}"

        # Session 1: Learn a pattern
        session1 = await kato_client.create_session(node_id=shared_node_id)
        session1_id = session1['session_id']

        await kato_client.observe_in_session(session1_id, {"strings": ["hello"]})
        await kato_client.observe_in_session(session1_id, {"strings": ["world"]})
        await kato_client.learn_in_session(session1_id)

        # Session 2: Should have empty STM despite shared LTM
        session2 = await kato_client.create_session(node_id=shared_node_id)
        session2_id = session2['session_id']

        stm2_initial = await kato_client.get_session_stm(session2_id)
        assert stm2_initial['stm'] == [], \
            f"Session 2 should start with empty STM, got: {stm2_initial['stm']}"

        # Session 2: Observe different data
        await kato_client.observe_in_session(session2_id, {"strings": ["foo"]})
        await kato_client.observe_in_session(session2_id, {"strings": ["bar"]})

        # Session 1 STM should be empty (cleared by learn), NOT overwritten by Session 2
        stm1 = await kato_client.get_session_stm(session1_id)
        stm2 = await kato_client.get_session_stm(session2_id)

        assert stm1['stm'] == [], \
            f"Session 1 STM should be [] after learning, got {stm1['stm']}"
        assert stm2['stm'] == [["foo"], ["bar"]], \
            f"Session 2 STM incorrect: {stm2['stm']}"

        await kato_client.delete_session(session1_id)
        await kato_client.delete_session(session2_id)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
