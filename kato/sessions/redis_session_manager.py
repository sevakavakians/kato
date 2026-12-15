"""
Redis-backed Session Manager for KATO

Provides persistent session storage using Redis, enabling:
- Session persistence across service restarts
- Horizontal scaling with shared session state
- Automatic expiration using Redis TTL
"""

import asyncio
import contextlib
import json
import logging
import uuid
from dataclasses import fields as dataclass_fields
from datetime import datetime, timedelta, timezone
from typing import Any

import redis.asyncio as redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ReadOnlyError, RedisError, WatchError

# Import SessionManager as base class only when needed
import kato.sessions.session_manager as session_manager_module
from kato.config.session_config import SessionConfiguration
from kato.config.settings import SESSION_TTL_MAX, redact_url, redis_socket_options
from kato.exceptions import ConcurrencyError, StorageError, ValidationError
from kato.monitoring.instrument import instrument_redis

# Import event broadcaster for WebSocket notifications
from kato.websocket import get_event_broadcaster

from .session_manager import SessionState

logger = logging.getLogger('kato.sessions.redis')

# Delete KEYS[1] only while it still holds ARGV[1]. Used for a node's
# active-session pointer, so deleting an old session never removes the pointer
# to a newer one.
_DELETE_IF_EQUALS = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


class RedisSessionManager(session_manager_module.SessionManager):
    """
    Redis-backed session manager for persistent, scalable session storage.

    This manager stores sessions in Redis instead of memory, providing:
    - Persistence across service restarts
    - Shared state across multiple KATO instances
    - Automatic expiration using Redis TTL features
    - Better scalability for high session counts
    """

    def __init__(
        self,
        redis_url: str = "redis://localhost:6379",
        default_ttl_seconds: int = 3600,
        key_prefix: str = "kato:session:",
        auto_extend: bool = True
    ):
        """
        Initialize Redis session manager.

        Args:
            redis_url: Redis connection URL
            default_ttl_seconds: Default session TTL
            key_prefix: Prefix for Redis keys
            auto_extend: Automatically extend session TTL on access (sliding window)
        """
        super().__init__(default_ttl_seconds)
        self.redis_url = redis_url
        self.key_prefix = key_prefix
        self.auto_extend = auto_extend
        self.redis_client: redis.Redis | None = None
        self._connected = False
        self._init_lock = asyncio.Lock()  # serialises the one-time client initialisation
        # Active session index (SET of active session_ids). SCARD avoids the
        # O(total-keyspace) cost of `KEYS kato:session:session-*` for counting.
        # Membership may drift if a session expires via Redis TTL without an
        # explicit delete_session() call — get_active_session_count is
        # documented as an approximation, so this is acceptable.
        self.active_sessions_key = f"{self.key_prefix}_active_index"

        logger.info(f"RedisSessionManager initialized with URL: {redact_url(redis_url)}, auto_extend: {auto_extend}")

    def _serialize_session_config(self, session_config: SessionConfiguration) -> dict[str, Any]:
        """
        Serialize SessionConfiguration for JSON storage.

        Args:
            session_config: SessionConfiguration instance

        Returns:
            Dictionary with JSON-serializable values
        """
        config_dict = session_config.to_dict()
        # Convert datetime fields to ISO strings
        if 'created_at' in config_dict and config_dict['created_at'] and hasattr(config_dict['created_at'], 'isoformat'):
            config_dict['created_at'] = config_dict['created_at'].isoformat()
        if 'updated_at' in config_dict and config_dict['updated_at'] and hasattr(config_dict['updated_at'], 'isoformat'):
            config_dict['updated_at'] = config_dict['updated_at'].isoformat()
        return config_dict

    def _deserialize_session(self, session_dict: dict[str, Any]) -> SessionState:
        """
        Deserialize a session from a dictionary.

        Args:
            session_dict: Dictionary representation of session

        Returns:
            SessionState instance
        """
        # Convert datetime strings back to datetime objects
        session_dict['created_at'] = datetime.fromisoformat(session_dict['created_at'])
        session_dict['last_accessed'] = datetime.fromisoformat(session_dict['last_accessed'])
        session_dict['expires_at'] = datetime.fromisoformat(session_dict['expires_at'])

        # Handle SessionConfiguration if present
        if 'session_config' in session_dict and session_dict['session_config']:
            if isinstance(session_dict['session_config'], dict):
                session_dict['session_config'] = SessionConfiguration.from_dict(session_dict['session_config'])
        else:
            # Create default session config if not present
            session_dict['session_config'] = SessionConfiguration()

        # Ensure metadata_accumulator exists (for backward compatibility)
        if 'metadata_accumulator' not in session_dict:
            session_dict['metadata_accumulator'] = []

        # Ensure max_metadata_size exists (for backward compatibility)
        if 'max_metadata_size' not in session_dict:
            session_dict['max_metadata_size'] = 1000

        # Ensure ttl_seconds exists (for backward compatibility)
        if 'ttl_seconds' not in session_dict:
            session_dict['ttl_seconds'] = self.default_ttl

        # Ensure percept_data exists (v3.0 backward compatibility)
        if 'percept_data' not in session_dict:
            session_dict['percept_data'] = {}

        # Ensure predictions exists (v3.0 backward compatibility)
        if 'predictions' not in session_dict:
            session_dict['predictions'] = []

        # Ignore fields this build does not know, so a record written by a
        # newer build still loads.
        known = {f.name for f in dataclass_fields(SessionState)}
        return SessionState(**{k: v for k, v in session_dict.items() if k in known})

    async def initialize(self):
        """Initialize Redis connection with thread-safe locking"""
        # One-time initialisation: without the lock, concurrent first requests
        # would each build a Redis client.
        async with self._init_lock:
            # Double-check pattern: recheck after acquiring lock
            if self._connected:
                return

            try:
                # Create Redis client with connection pool
                self.redis_client = redis.from_url(
                    self.redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                    max_connections=50,
                    **redis_socket_options(),
                )
                # Count, time and fail-count every command (kato/monitoring).
                instrument_redis(self.redis_client, 'sessions')

                # Test connection
                await self.redis_client.ping()
                self._connected = True

                logger.info("Redis connection established")

                # One-time backfill of the active-sessions index from any
                # session keys persisted by an older build. Uses non-blocking
                # SCAN so it doesn't pin the Redis main thread.
                asyncio.create_task(self._backfill_active_sessions_index())

                # Start cleanup task
                if not self._cleanup_task:
                    self._cleanup_task = asyncio.create_task(self._cleanup_loop())

            except Exception as e:
                logger.error(f"Failed to connect to Redis: {e}")
                raise

    async def _backfill_active_sessions_index(self) -> None:
        """
        Populate the active-sessions index from existing session keys.

        Runs once after Redis connect. Skipped if the index already has
        entries (assumes a recent build is responsible). Uses SCAN (cursor-
        based, non-blocking) instead of KEYS to avoid stalling Redis.
        """
        try:
            existing = await self.redis_client.scard(self.active_sessions_key)
            if existing:
                logger.info(f"Active sessions index already populated ({existing} entries) — skipping backfill")
                return

            session_ids: list[str] = []
            match = f"{self.key_prefix}session-*"
            async for key in self.redis_client.scan_iter(match=match, count=1000):
                session_ids.append(key[len(self.key_prefix):])

            if not session_ids:
                logger.info("No existing session keys found — active sessions index left empty")
                return

            # SADD in chunks to keep individual commands small.
            chunk = 1000
            for i in range(0, len(session_ids), chunk):
                await self.redis_client.sadd(self.active_sessions_key, *session_ids[i:i + chunk])

            logger.info(f"Backfilled active sessions index with {len(session_ids)} session ids")
        except Exception as e:
            logger.warning(f"Failed to backfill active sessions index: {e}")

    async def get_or_create_session(
        self,
        node_id: str,
        config: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        ttl_seconds: int | None = None
    ) -> SessionState:
        """
        Get existing session for a node or create a new one.

        This enables session persistence across requests from the same node.

        Args:
            node_id: Node identifier (required for processor isolation)
            config: Optional session configuration parameters
            metadata: Optional session metadata
            ttl_seconds: Session TTL (uses default if not specified)

        Returns:
            SessionState for this node (existing or newly created)
        """
        if not self._connected:
            await self.initialize()

        # Use a node-specific key to track their active session
        node_session_key = f"{self.key_prefix}node:{node_id}:active"

        # Check if node has an active session
        session_id = await self.redis_client.get(node_session_key)

        if session_id:
            # Try to get the existing session
            session = await self.get_session(session_id)
            if session and not session.is_expired():
                session.update_access()
                await self.update_session(session)
                logger.info(f"Returning existing session {session.session_id} for node {node_id}")
                return session
            else:
                # Session expired or not found, clear the reference
                await self.redis_client.delete(node_session_key)

        # No existing session, create new one
        session = await self.create_session(node_id, config, metadata, ttl_seconds)

        # Store the session ID for this node
        ttl = ttl_seconds or self.default_ttl
        await self.redis_client.setex(node_session_key, ttl, session.session_id)

        logger.info(f"Created new session {session.session_id} for node {node_id}")
        return session

    async def create_session(
        self,
        node_id: str,
        config: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        ttl_seconds: int | None = None
    ) -> SessionState:
        """
        Create a new session and store in Redis.

        Args:
            node_id: Node identifier (required for processor isolation)
            config: Optional session configuration parameters
            metadata: Optional session metadata
            ttl_seconds: Session TTL (uses default if not specified)

        Returns:
            New SessionState instance
        """
        if not self._connected:
            await self.initialize()

        session_id = f"session-{uuid.uuid4().hex}-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        logger.debug(f"Starting create_session for session_id: {session_id}, node_id: {node_id}")
        ttl = ttl_seconds or self.default_ttl

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=ttl)

        # Initialize session configuration
        session_config = SessionConfiguration(session_id=session_id, node_id=node_id)

        # Apply config if provided
        if config:
            if not session_config.update(config):
                # update() rolls back atomically on failure. Silently keeping the
                # defaults here would hand the caller a session that does not do
                # what they asked for.
                raise ValidationError(
                    field_name="config",
                    field_value=config,
                    message=(
                        "Invalid session configuration; no changes were applied. "
                        "Check value ranges (e.g. recall_threshold must be > 0.0 "
                        "and <= 1.0)."
                    ),
                )

        session = SessionState(
            session_id=session_id,
            node_id=node_id,
            created_at=now,
            last_accessed=now,
            expires_at=expires_at,
            ttl_seconds=ttl,  # Store session-specific TTL for auto-extension
            stm=[],
            emotives_accumulator=[],
            metadata_accumulator=[],
            time=0,
            metadata=metadata or {},
            access_count=0,
            session_config=session_config
        )

        logger.debug(f"About to save session {session_id} to Redis with TTL {ttl}s")
        # Store in Redis with TTL
        await self._save_session(session, ttl)
        logger.debug(f"Session {session_id} saved successfully")

        # Track in active-sessions index for O(1) counting via SCARD.
        try:
            await self.redis_client.sadd(self.active_sessions_key, session_id)
        except Exception as e:
            logger.warning(f"Failed to add {session_id} to active sessions index: {e}")

        # Create lock for this session (use setdefault for safety)
        self.session_locks.setdefault(session_id, asyncio.Lock())

        logger.info(f"Created session {session_id} for node {node_id} with {ttl}s TTL")

        # Broadcast session.created event to WebSocket clients
        try:
            broadcaster = get_event_broadcaster()
            event = {
                "event_type": "session.created",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "session_id": session_id,
                    "node_id": node_id,
                    "created_at": session.created_at.isoformat()
                }
            }
            await broadcaster.broadcast_event(event)
            logger.debug(f"Broadcasted session.created event for {session_id}")
        except Exception as e:
            # Don't fail session creation if broadcast fails
            logger.warning(f"Failed to broadcast session.created event: {e}")

        return session

    async def get_session(self, session_id: str, check_only: bool = False) -> SessionState | None:
        """
        Get session from Redis.

        Args:
            session_id: Session identifier
            check_only: If True, retrieve without auto-extending (for testing expiration)

        Returns:
            SessionState if found and not expired, None otherwise
        """
        logger.debug(f"Starting get_session for session_id: {session_id}, connected: {self._connected}")
        if not self._connected:
            logger.debug("Not connected, initializing Redis connection")
            await self.initialize()

        key = f"{self.key_prefix}{session_id}"
        logger.debug(f"Looking for Redis key: {key}")

        try:
            # Read the record and its remaining TTL in one round trip. The key's
            # TTL is the only expiry clock: Redis deletes the key when it runs
            # out, so a key that exists is a live session. The expires_at stored
            # in the record is only rewritten on save, so after a stretch of
            # reads it is stale and must not be trusted.
            async with self.redis_client.pipeline(transaction=False) as pipe:
                pipe.get(key)
                pipe.pttl(key)
                session_data, pttl_ms = await pipe.execute()
            logger.debug(f"Redis GET returned: {'DATA' if session_data else 'NULL'} for {key}")

            if not session_data:
                logger.debug(f"Session {session_id} NOT FOUND in Redis")
                return None

            # Deserialize session
            try:
                session_dict = json.loads(session_data)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to decode JSON for session {session_id}: {e}")
                logger.error(f"Raw data: {session_data}")
                return None
            except Exception as e:
                logger.error(f"Unexpected error loading JSON for session {session_id}: {e}")
                import traceback
                logger.error(f"Traceback: {traceback.format_exc()}")
                return None
            try:
                session = self._deserialize_session(session_dict)
            except Exception as e:
                logger.error(f"Failed to deserialize session {session_id}: {e}")
                logger.error(f"Session dict: {session_dict}")
                import traceback
                logger.error(f"Traceback: {traceback.format_exc()}")
                return None

            now = datetime.now(timezone.utc)
            if pttl_ms is not None and pttl_ms > 0:
                session.expires_at = now + timedelta(milliseconds=pttl_ms)
            elif pttl_ms == -2:
                # The key expired between the GET and the PTTL.
                return None
            # pttl_ms == -1: a key without a TTL never expires; keep the stored value.

            # Update access time and expiration (unless check_only mode)
            if not check_only:
                session.update_access()

                # Auto-extend session TTL on access (sliding window). EXPIRE
                # touches only the TTL, never the record, so a read cannot
                # overwrite a concurrent writer's state.
                if self.auto_extend:
                    try:
                        if not await self.redis_client.expire(key, session.ttl_seconds):
                            # The key vanished (expired or deleted) since the GET.
                            return None
                        session.expires_at = now + timedelta(seconds=session.ttl_seconds)
                        logger.debug(f"Session {session_id} TTL extended to {session.ttl_seconds}s in Redis")
                    except Exception as expire_error:
                        logger.error(f"Failed to extend TTL for {session_id}: {expire_error}")
                        # Don't fail the request - session will retry on next access

            # Ensure lock exists (atomic operation)
            self.session_locks.setdefault(session_id, asyncio.Lock())

            return session

        except RedisError as e:
            # Redis could not answer. That is not "no such session": reporting
            # it as one made clients recreate a session that still existed.
            logger.error(f"Redis error reading session {session_id}: {e}")
            raise StorageError(
                storage_type="redis", operation="read_session", resource_id=session_id,
                message=f"Could not read session {session_id} from Redis: {e}",
            ) from e
        except Exception as e:
            logger.error(f"Error getting session {session_id}: {e}")
            return None

    async def update_session(self, session: SessionState) -> bool:
        """
        Save a session's state to Redis.

        Returns:
            True when saved; False when the session no longer exists (it
            expired or was deleted while the request ran) -- it is never
            brought back.

        Raises:
            StorageError: Redis did not take the write. Connection drops and
                a replica in read-only mode are retried briefly first; other
                failures (out of memory, permissions, a timeout that already
                used its budget) are not.
        """
        if not self._connected:
            await self.initialize()

        # Enforce limits before saving
        session.enforce_limits()

        # The record carries the revision it will have once saved; roll it back
        # if the save does not happen.
        session.revision += 1
        delays = (0.05, 0.15)
        try:
            for attempt in range(len(delays) + 1):
                try:
                    # Overwrite only a session that still exists (SET XX): a
                    # save must never bring back a session that expired or was
                    # deleted while the request ran. With auto-extend the save
                    # restarts the sliding window; without it the key keeps its
                    # remaining TTL (KEEPTTL).
                    if self.auto_extend:
                        session.expires_at = datetime.now(timezone.utc) + timedelta(seconds=session.ttl_seconds)
                        saved = await self._write_existing_session(session, ttl_seconds=session.ttl_seconds)
                    else:
                        saved = await self._write_existing_session(session, ttl_seconds=None)
                    break
                except (RedisConnectionError, ReadOnlyError) as e:
                    if attempt == len(delays):
                        raise
                    logger.warning(f"Retrying save of session {session.session_id} after: {e}")
                    await asyncio.sleep(delays[attempt])
        except RedisError as e:
            session.revision -= 1
            logger.error(f"Could not save session {session.session_id}: {e}")
            raise StorageError(
                storage_type="redis", operation="save_session", resource_id=session.session_id,
                message=f"Could not save session {session.session_id} to Redis: {e}",
            ) from e

        if not saved:
            session.revision -= 1
            logger.info(f"Session {session.session_id} expired or was deleted before it could be saved")
        return saved

    # ------------------------------------------------------------ learn receipts

    def _learn_receipt_key(self, session_id: str) -> str:
        return f"kato:learn_receipt:{session_id}"

    async def get_learn_receipt(self, session_id: str) -> dict[str, Any] | None:
        """The receipt of this session's last learn, if one was written."""
        try:
            raw = await self.redis_client.get(self._learn_receipt_key(session_id))
        except RedisError as e:
            raise StorageError(storage_type="redis", operation="read_learn_receipt",
                               resource_id=session_id) from e
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    async def put_learn_receipt(self, session_id: str, receipt: dict[str, Any], ttl_seconds: int) -> bool:
        """Record a learn that happened; True if the receipt was stored."""
        try:
            await self.redis_client.set(self._learn_receipt_key(session_id), json.dumps(receipt),
                                        ex=max(1, int(ttl_seconds)))
            return True
        except RedisError as e:
            logger.warning(f"Could not write the learn receipt for {session_id}: {e}")
            return False

    async def delete_session(self, session_id: str) -> bool:
        """
        Delete session from Redis and clean up node tracking key.

        Args:
            session_id: Session identifier

        Returns:
            True if deleted or session was found, False if not found
        """
        if not self._connected:
            await self.initialize()

        key = f"{self.key_prefix}{session_id}"
        try:
            return await self._delete_session(session_id, key)
        except RedisError as e:
            logger.error(f"Redis error deleting session {session_id}: {e}")
            raise StorageError(
                storage_type="redis", operation="delete_session", resource_id=session_id,
                message=f"Could not delete session {session_id} from Redis: {e}",
            ) from e

    async def _delete_session(self, session_id: str, key: str) -> bool:
        # Read the raw record for its node_id. Not get_session(): that one
        # extends the TTL and, in older code, deleted expired sessions by
        # calling back into this method, which recursed without end.
        raw = await self.redis_client.get(key)
        node_id = None
        if raw:
            try:
                node_id = json.loads(raw).get('node_id')
            except (json.JSONDecodeError, AttributeError):
                logger.warning(f"Session {session_id} record is not valid JSON; deleting it anyway")

        # Delete session from Redis, with its learn receipt
        deleted = await self.redis_client.delete(key)
        await self.redis_client.delete(self._learn_receipt_key(session_id))

        # Drop from active-sessions index regardless of whether the key was
        # found (handles cleanup after TTL expiry without a prior delete call).
        try:
            await self.redis_client.srem(self.active_sessions_key, session_id)
        except Exception as e:
            logger.warning(f"Failed to remove {session_id} from active sessions index: {e}")

        # Drop the node's active-session pointer, but only if it still names
        # this session: a newer session for the same node keeps its pointer.
        if node_id:
            node_session_key = f"{self.key_prefix}node:{node_id}:active"
            await self.redis_client.eval(_DELETE_IF_EQUALS, 1, node_session_key, session_id)
            logger.info(f"Deleted session {session_id} and node tracking key for {node_id}")

        # Remove lock
        if session_id in self.session_locks:
            del self.session_locks[session_id]

        # Broadcast session.destroyed event to WebSocket clients if session existed
        if raw:
            try:
                broadcaster = get_event_broadcaster()
                event = {
                    "event_type": "session.destroyed",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "data": {
                        "session_id": session_id,
                        "destroyed_at": datetime.now(timezone.utc).isoformat(),
                        "reason": "explicit_delete"
                    }
                }
                await broadcaster.broadcast_event(event)
                logger.debug(f"Broadcasted session.destroyed event for {session_id}")
            except Exception as e:
                # Don't fail session deletion if broadcast fails
                logger.warning(f"Failed to broadcast session.destroyed event: {e}")

        # Return True if we cleaned up a session
        if deleted or raw:
            logger.info(f"Deleted session {session_id}")
            return True

        return False

    async def extend_session(self, session_id: str, ttl_seconds: int) -> bool:
        """
        Give a session a new TTL, counted from now.

        The new TTL also becomes the session's sliding window: later accesses
        extend it by this amount, not by the TTL it was created with. The
        record is rewritten with an optimistic WATCH/MULTI transaction (no
        lock), so a concurrent save is never overwritten with stale state; a
        conflict is retried.

        Args:
            session_id: Session identifier
            ttl_seconds: New TTL from now (1 .. SESSION_TTL_MAX seconds)

        Returns:
            True if extended, False if session not found

        Raises:
            ValidationError: ttl_seconds out of range
            ConcurrencyError: the record kept changing under every retry
        """
        if not 1 <= ttl_seconds <= SESSION_TTL_MAX:
            raise ValidationError(
                field_name="ttl_seconds",
                field_value=ttl_seconds,
                message=f"ttl_seconds must be between 1 and {SESSION_TTL_MAX}",
            )
        if not self._connected:
            await self.initialize()

        key = f"{self.key_prefix}{session_id}"
        for _attempt in range(5):
            async with self.redis_client.pipeline(transaction=True) as pipe:
                try:
                    await pipe.watch(key)
                    raw = await pipe.get(key)
                    if raw is None:
                        return False
                    record = json.loads(raw)
                    record['ttl_seconds'] = ttl_seconds
                    record['expires_at'] = (
                        datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
                    ).isoformat()
                    pipe.multi()
                    pipe.set(key, json.dumps(record), ex=ttl_seconds, xx=True)
                    result = await pipe.execute()
                except WatchError:
                    continue
            if result and result[0]:
                logger.info(f"Extended session {session_id}: TTL {ttl_seconds}s from now")
                return True
            return False
        raise ConcurrencyError(resource_id=session_id, operation="extend_session")

    async def clear_session_stm(self, session_id: str) -> bool:
        """
        Clear STM for a session.

        Args:
            session_id: Session identifier

        Returns:
            True if cleared, False if session not found
        """
        session = await self.get_session(session_id)
        if not session:
            return False

        session.discard_stm()
        session.time = 0
        session.percept_data = {}
        session.predictions = []

        return await self.update_session(session)

    def get_active_session_count(self) -> int:
        """
        Get count of active sessions (sync API).

        The Redis client here is async-only, so this sync entry point
        always returns the in-memory locks count. Use the async variant
        for an authoritative count.
        """
        return len(self.session_locks)

    async def get_active_session_count_async(self) -> int:
        """
        Async version - Get count of active sessions.

        Note: This is an approximation in Redis-backed mode.
        For exact count, use get_all_sessions().
        """
        # Ensure we're connected
        await self.initialize()

        # In Redis mode, count via SCARD on the maintained active-sessions index.
        # Avoids the O(total-keyspace) cost of `KEYS kato:session:session-*`.
        if self.redis_client:
            try:
                return await self.redis_client.scard(self.active_sessions_key) or 0
            except Exception as e:
                logger.warning(f"Failed to read active sessions index, using fallback: {e}")
                return len(self.session_locks)
        return len(self.session_locks)  # Approximate based on local locks

    async def get_session_lock(self, session_id: str) -> asyncio.Lock | None:
        """
        Get the lock for a specific session.

        Args:
            session_id: Session identifier

        Returns:
            asyncio.Lock for the session, None if session doesn't exist
        """
        logger.debug(f"Getting lock for session: {session_id}")
        # For Redis sessions, check if session exists first
        # Check Redis directly without calling get_session to avoid recursion
        if not self._connected:
            await self.initialize()

        key = f"{self.key_prefix}{session_id}"
        logger.debug(f"Calling Redis EXISTS for key: {key}")
        try:
            session_exists = await self.redis_client.exists(key)
        except RedisError as e:
            raise StorageError(
                storage_type="redis", operation="check_session", resource_id=session_id,
                message=f"Could not check session {session_id} in Redis: {e}",
            ) from e
        logger.debug(f"Redis EXISTS returned: {session_exists} for {key}")
        if not session_exists:
            logger.debug(f"Session {session_id} NOT FOUND - returning None")
            return None

        # Ensure lock exists for this session (atomic operation)
        return self.session_locks.setdefault(session_id, asyncio.Lock())

    async def get_all_sessions(self) -> list[SessionState]:
        """
        Get all sessions from Redis.

        Returns:
            List of all non-expired sessions
        """
        if not self._connected:
            await self.initialize()

        sessions = []

        # Scan session records only: the prefix also holds node pointers and the
        # active-sessions index. check_only, so taking stats does not extend
        # every session's TTL.
        pattern = f"{self.key_prefix}session-*"
        cursor = 0

        while True:
            cursor, keys = await self.redis_client.scan(
                cursor, match=pattern, count=100
            )

            for key in keys:
                session_id = key.replace(self.key_prefix, "")
                session = await self.get_session(session_id, check_only=True)
                if session:
                    sessions.append(session)

            if cursor == 0:
                break

        return sessions

    def get_session_stats(self) -> dict[str, Any]:
        """
        Get session statistics.

        Note: This is synchronous for compatibility but returns
        approximate values in Redis mode.
        """
        # Return approximate stats based on local state
        return {
            "total_sessions": len(self.session_locks),
            "active_sessions": len(self.session_locks),
            "expired_sessions": 0,  # Unknown in Redis mode
            "backend": "redis",
            "redis_url": redact_url(self.redis_url)
        }

    async def get_session_stats_async(self) -> dict[str, Any]:
        """
        Get detailed session statistics (async version).

        Returns:
            Detailed statistics about sessions
        """
        sessions = await self.get_all_sessions()
        active_sessions = [s for s in sessions if not s.is_expired()]

        return {
            "total_sessions": len(sessions),
            "active_sessions": len(active_sessions),
            "expired_sessions": len(sessions) - len(active_sessions),
            "nodes_with_sessions": len({s.node_id for s in active_sessions if s.node_id}),
            "average_stm_size": sum(len(s.stm) for s in active_sessions) / max(len(active_sessions), 1),
            "total_stm_events": sum(len(s.stm) for s in active_sessions),
            "backend": "redis",
            "redis_url": redact_url(self.redis_url)
        }

    async def shutdown(self):
        """Clean shutdown of Redis connection"""
        logger.info("Shutting down RedisSessionManager...")

        # Cancel cleanup task
        if self._cleanup_task:
            self._cleanup_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._cleanup_task
            # Cleared, so a later create can start the loop again (the start
            # check is `if not self._cleanup_task`, and a cancelled task is truthy).
            self._cleanup_task = None

        # Close Redis connection. aclose(), not close(): redis-py deprecated the
        # async close() in 5.0.1.
        if self.redis_client:
            await self.redis_client.aclose()
            self._connected = False

        logger.info("RedisSessionManager shutdown complete")

    def _session_payload(self, session: SessionState) -> str:
        """Serialize a session record to JSON."""
        session_dict = {
            'session_id': session.session_id,
            'node_id': session.node_id,
            'created_at': session.created_at.isoformat(),
            'last_accessed': session.last_accessed.isoformat(),
            'expires_at': session.expires_at.isoformat(),
            'ttl_seconds': session.ttl_seconds,
            'stm': session.stm,
            'emotives_accumulator': session.emotives_accumulator,
            'metadata_accumulator': session.metadata_accumulator,
            'time': session.time,
            'percept_data': session.percept_data,  # v3.0: session-isolated percept
            'predictions': session.predictions,  # v3.0: session-isolated predictions
            'metadata': session.metadata,
            'access_count': session.access_count,
            'max_stm_size': session.max_stm_size,
            'max_emotives_size': session.max_emotives_size,
            'max_metadata_size': session.max_metadata_size,
            'revision': session.revision,
            'session_config': self._serialize_session_config(session.session_config) if session.session_config else None
        }
        return json.dumps(session_dict)

    async def _save_session(self, session: SessionState, ttl_seconds: int):
        """
        Store a new session record with its TTL (SET NX EX).

        Raises:
            RuntimeError: a record with this session id already exists
        """
        key = f"{self.key_prefix}{session.session_id}"
        payload = self._session_payload(session)
        logger.debug(f"Creating session key {key} with TTL {ttl_seconds}s ({len(payload)} bytes)")
        if not await self.redis_client.set(key, payload, ex=ttl_seconds, nx=True):
            raise RuntimeError(f"Session key {key} already exists")

    async def _write_existing_session(self, session: SessionState, ttl_seconds: int | None) -> bool:
        """
        Overwrite a live session record (SET XX).

        ttl_seconds restarts the key's TTL; None keeps the remaining TTL
        (KEEPTTL). Returns False when the key no longer exists, so a session
        that expired or was deleted mid-request is never brought back.
        """
        key = f"{self.key_prefix}{session.session_id}"
        payload = self._session_payload(session)
        if ttl_seconds is None:
            result = await self.redis_client.set(key, payload, xx=True, keepttl=True)
        else:
            result = await self.redis_client.set(key, payload, xx=True, ex=ttl_seconds)
        return bool(result)

    async def _cleanup_loop(self):
        """
        Background cleanup task.

        Note: Redis handles expiration automatically, but this can
        clean up local locks for expired sessions.
        """
        while True:
            try:
                await asyncio.sleep(self._cleanup_interval)

                # Clean up locks for non-existent sessions
                for session_id in list(self.session_locks.keys()):
                    key = f"{self.key_prefix}{session_id}"
                    if not await self.redis_client.exists(key):
                        del self.session_locks[session_id]
                        logger.debug(f"Cleaned up lock for expired session {session_id}")

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in cleanup loop: {e}")


# Singleton instance management
_redis_session_manager: RedisSessionManager | None = None


def get_redis_session_manager(
    redis_url: str | None = None,
    **kwargs
) -> RedisSessionManager:
    """
    Get or create the singleton Redis session manager.

    Args:
        redis_url: Redis connection URL
        **kwargs: Additional arguments for RedisSessionManager

    Returns:
        RedisSessionManager singleton instance
    """
    global _redis_session_manager

    if _redis_session_manager is None:
        logger.debug("Creating new RedisSessionManager in get_redis_session_manager()")
        redis_url = redis_url or "redis://localhost:6379"
        _redis_session_manager = RedisSessionManager(redis_url=redis_url, **kwargs)
    else:
        logger.debug("Returning cached RedisSessionManager")

    return _redis_session_manager
