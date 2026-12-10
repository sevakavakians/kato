"""
Shared pytest fixtures for KATO tests.
"""

import asyncio
import contextlib
import os
import uuid

import pytest
import pytest_asyncio
from fixtures.endpoints import get_endpoints
from fixtures.endpoints import redis_client as endpoints_redis_client
from fixtures.kato_session_client import KatoSessionClient
from fixtures.redis_test_cleanup import clear_test_session_state, test_node_prefixes
from fixtures.store_test_cleanup import purge_test_patterns


def pytest_configure(config):
    # Registered here as well as in tests/pytest.ini so they exist whichever
    # inifile pytest picks (tests/pytest.ini or pyproject.toml).
    config.addinivalue_line(
        "markers", "live: needs the isolated live-test stack (tests/livestack/stack.sh)")
    config.addinivalue_line(
        "markers", "harness: proves a live-test harness mechanism works on this stack")
    config.addinivalue_line(
        "markers", "bug(id): the live test that reproduces bug <id> from the bug-fix programme")


@pytest.fixture(scope="session", autouse=True)
def flush_redis_before_tests():
    """Clear stale test-created session state from Redis before the test session.

    Deletes only sessions (plus their node pointers, active-index entries and
    distributed-STM streams) whose node_id carries a test prefix - see
    fixtures/redis_test_cleanup.py. Sessions belonging to live clients on the
    same Redis are left untouched, so running the suite next to a training
    notebook, or two suites at once, no longer destroys their sessions.

    Also purges learned patterns from earlier runs. Sessions are transient but
    patterns are durable by design, so nothing used to remove them and a shared
    stack accumulated them without limit - 16,821 patterns on the stack examined
    while this was written, mostly from `stress_200_*` runs long since finished.
    Corpus size feeds total_unique_patterns, the symbol statistics behind
    prediction metrics, and the number of candidates reaching the filter
    pipeline, so the pile made the suite progressively slower and its
    timing-sensitive tests less reproducible. Only kb_ids carrying a test node
    prefix are dropped; see fixtures/store_test_cleanup.py. Set
    KATO_TEST_KEEP_PATTERNS=1 to keep them.

    History: this fixture once ran FLUSHALL (destroying durable pattern
    metadata for every kb_id), then deleted every kato:session:* key
    (destroying every live session). Set KATO_TEST_REDIS_FLUSHALL=1 to opt
    back into a full FLUSHALL - only against a Redis dedicated to testing.
    """
    try:
        client = endpoints_redis_client()

        if os.environ.get("KATO_TEST_REDIS_FLUSHALL") == "1":
            client.flushall()
            print("\n⚠ Redis FLUSHALL (KATO_TEST_REDIS_FLUSHALL=1) - all keys destroyed")
        else:
            counts = clear_test_session_state(client)
            print(f"\n✓ Cleared {counts['sessions_deleted']} stale test sessions "
                  f"(node prefixes {', '.join(test_node_prefixes())}); "
                  f"left {counts['sessions_kept']} live session(s) untouched")
    except Exception as e:
        # Redis may not be running for some tests, which is okay.
        print(f"\n⚠ Warning: Could not clear Redis session state: {e}")
        client = None

    if os.environ.get("KATO_TEST_KEEP_PATTERNS") == "1":
        print("✓ Keeping learned patterns from earlier runs (KATO_TEST_KEEP_PATTERNS=1)")
    else:
        # Never raises; a cleanup that cannot run must not fail the suite.
        purged = purge_test_patterns(redis_client=client)
        if purged["kb_ids"] or purged["idle_kb_ids"]:
            print(f"✓ Purged {purged['kb_ids']} stale test kb_id(s) with patterns and "
                  f"{purged['idle_kb_ids']} idle one(s) without: "
                  f"{purged['partitions_dropped']} ClickHouse partition(s), "
                  f"{purged['redis_keys_deleted']} Redis key(s), "
                  f"{purged['collections_deleted']} Qdrant collection(s)"
                  + (f", {purged['failures']} failure(s)" if purged["failures"] else ""))
        else:
            print("✓ No stale test data to purge")
        if purged["idle_tracked"]:
            print(f"✓ Watching {purged['idle_tracked']} test kb_id(s) without patterns "
                  "for idleness")
    yield


@pytest_asyncio.fixture
async def kato_client():
    """Fixture that provides an async KATO session client."""
    # KATO_BASE_URL, defaulting to the single instance on localhost:8000.
    base_url = get_endpoints().kato_base_url

    # Create and yield the client
    async with KatoSessionClient(base_url) as client:
        yield client


@pytest_asyncio.fixture
async def isolated_session(kato_client):
    """Fixture that creates an isolated session for testing."""
    # Create a unique session for this test
    test_id = str(uuid.uuid4())[:8]
    session = await kato_client.create_session(
        node_id=f"test_node_{test_id}",
        ttl_seconds=60,  # Short TTL for tests
        metadata={"test": True, "test_id": test_id}
    )

    # Yield the session for the test to use
    yield session

    # Cleanup: Try to delete the session
    with contextlib.suppress(Exception):
        await kato_client.delete_session(session["session_id"])


@pytest.fixture(scope="session")
def event_loop():
    """Create an event loop for the test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()
