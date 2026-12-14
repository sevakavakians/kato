"""
KATO Session Management Implementation

This module provides multi-user session isolation to prevent STM collision.
Each user/session maintains completely isolated state.

Critical requirement: Multiple users must be able to maintain separate STM
sequences without any data collision.
"""

import asyncio
import contextlib
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from kato.config.session_config import SessionConfiguration
from kato.exceptions import ValidationError

logger = logging.getLogger('kato.sessions.manager')


@dataclass
class SessionState:
    """State for a node session with its own configuration"""
    session_id: str
    node_id: str  # Node that owns this session
    created_at: datetime
    last_accessed: datetime
    expires_at: datetime
    ttl_seconds: int = 3600  # Session-specific TTL for auto-extension

    # Session-specific STM state (node's LTM is in their processor)
    stm: list[list[str]] = field(default_factory=list)
    emotives_accumulator: list[dict[str, float]] = field(default_factory=list)
    metadata_accumulator: list[dict[str, Any]] = field(default_factory=list)
    time: int = 0

    # Session-specific percept and cognition data (v3.0: session isolation)
    percept_data: dict[str, Any] = field(default_factory=dict)
    predictions: list = field(default_factory=list)

    # Session-specific configuration (replaces user_config)
    session_config: SessionConfiguration = field(default_factory=lambda: SessionConfiguration())

    # Metadata
    metadata: dict[str, Any] = field(default_factory=dict)
    access_count: int = 0

    # Resource limits
    max_stm_size: int = 1000
    max_emotives_size: int = 1000
    max_metadata_size: int = 1000

    # Bumped by every successful save. A learn receipt records the revision it
    # was taken at, so a retried learn can tell "my save failed, the STM is
    # the one I already learned" from "this STM was observed again later".
    revision: int = 0

    def is_expired(self) -> bool:
        """Check if session has expired"""
        return datetime.now(timezone.utc) > self.expires_at

    def update_access(self):
        """Update last access time and count"""
        self.last_accessed = datetime.now(timezone.utc)
        self.access_count += 1

    def apply_observe_result(self, result: dict[str, Any]) -> None:
        """
        Take on the state an observe returned (KatoProcessor.observe's result).

        The request-local result['vector_search'] diagnostics are deliberately
        not kept: they belong to the response, not to the session.
        """
        self.stm = result['stm']
        self.emotives_accumulator = result['emotives_accumulator']
        self.metadata_accumulator = result['metadata_accumulator']
        self.time = result['time']
        self.percept_data = result['percept_data']
        self.predictions = result.get('predictions', [])

    def apply_learn_result(self) -> None:
        """
        Apply the outcome of a learn to this session.

        Learning consumes everything accumulated for the pattern: the STM is
        emptied and the emotives and metadata accumulators are reset, so they
        cannot leak into the next pattern. clear-stm resets the same
        accumulators (discard_stm).
        """
        self.stm = []
        self.emotives_accumulator = []
        self.metadata_accumulator = []

    def discard_stm(self) -> None:
        """
        Drop the events in the STM without learning them.

        The emotives and metadata accumulators hold what was observed with those
        events, so they go with the STM. Left behind, they would be stored with
        the next pattern learned in this session, which the dropped events are
        not part of. The session clock, percept and predictions are untouched.
        """
        self.stm = []
        self.emotives_accumulator = []
        self.metadata_accumulator = []

    def enforce_limits(self):
        """Enforce resource limits on session data"""
        # Trim STM if too large (keep most recent)
        if len(self.stm) > self.max_stm_size:
            self.stm = self.stm[-self.max_stm_size:]
            logger.warning(f"Session {self.session_id} STM trimmed to {self.max_stm_size} events")

        # Trim emotives if too large
        if len(self.emotives_accumulator) > self.max_emotives_size:
            self.emotives_accumulator = self.emotives_accumulator[-self.max_emotives_size:]

        # Trim metadata if too large
        if len(self.metadata_accumulator) > self.max_metadata_size:
            self.metadata_accumulator = self.metadata_accumulator[-self.max_metadata_size:]


class SessionManager:
    """
    Manages node sessions with complete isolation.

    This is the core component that enables multiple nodes to use KATO
    simultaneously without data collision.
    """

    def __init__(self, default_ttl_seconds: int = 3600):
        """
        Initialize session manager.

        Args:
            default_ttl_seconds: Default session TTL (1 hour)
        """
        self.sessions: dict[str, SessionState] = {}
        self.learn_receipts: dict[str, dict[str, Any]] = {}
        self.default_ttl = default_ttl_seconds
        self.session_locks: dict[str, asyncio.Lock] = {}
        self._cleanup_task = None
        self._cleanup_interval = 300  # 5 minutes

        logger.info(f"SessionManager initialized with {default_ttl_seconds}s default TTL")

    async def get_or_create_session(
        self,
        node_id: str,
        config: Optional[dict[str, Any]] = None,
        metadata: Optional[dict[str, Any]] = None,
        ttl_seconds: Optional[int] = None
    ) -> SessionState:
        """
        Get existing session for a node or create a new one.

        Args:
            node_id: Node identifier (required for processor isolation)
            config: Optional session configuration parameters
            metadata: Optional session metadata
            ttl_seconds: Session TTL (uses default if not specified)

        Returns:
            SessionState for this node (existing or newly created)
        """
        # Look for existing session for this node
        for session_id, session in self.sessions.items():
            if session.node_id == node_id and not session.is_expired():
                # Found existing session for this node
                session.update_access()
                logger.debug(f"Returning existing session {session_id} for node {node_id}")
                return session

        # No existing session, create new one
        return await self.create_session(node_id, config, metadata, ttl_seconds)

    async def create_session(
        self,
        node_id: str,
        config: Optional[dict[str, Any]] = None,
        metadata: Optional[dict[str, Any]] = None,
        ttl_seconds: Optional[int] = None
    ) -> SessionState:
        """
        Create a new isolated session with its own configuration.

        Args:
            node_id: Node identifier (required for processor isolation)
            config: Optional session configuration parameters
            metadata: Optional session metadata
            ttl_seconds: Session TTL (uses default if not specified)

        Returns:
            New SessionState with unique session_id
        """
        # Generate cryptographically secure session ID
        session_id = f"session-{uuid.uuid4().hex}-{int(time.time() * 1000)}"

        now = datetime.now(timezone.utc)
        ttl = ttl_seconds or self.default_ttl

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
            expires_at=now + timedelta(seconds=ttl),
            ttl_seconds=ttl,  # Store session-specific TTL
            metadata=metadata or {},
            session_config=session_config
        )

        # Store session
        self.sessions[session_id] = session

        # Create session-specific lock
        self.session_locks[session_id] = asyncio.Lock()

        logger.info(f"Created session {session_id} for node {node_id} (node has dedicated processor)")

        # Start cleanup task if not running
        if not self._cleanup_task:
            self._cleanup_task = asyncio.create_task(self._cleanup_loop())

        return session

    async def get_session(self, session_id: str) -> Optional[SessionState]:
        """
        Retrieve session by ID.

        Args:
            session_id: Session identifier

        Returns:
            SessionState if found and not expired, None otherwise
        """
        session = self.sessions.get(session_id)

        if not session:
            logger.debug(f"Session {session_id} not found")
            return None

        if session.is_expired():
            logger.info(f"Session {session_id} has expired")
            await self.delete_session(session_id)
            return None

        # Update access time
        session.update_access()

        return session

    async def get_session_lock(self, session_id: str) -> Optional[asyncio.Lock]:
        """
        Get the lock for a specific session.

        Args:
            session_id: Session identifier

        Returns:
            asyncio.Lock for the session, None if session doesn't exist
        """
        if session_id not in self.sessions:
            return None

        if session_id not in self.session_locks:
            self.session_locks[session_id] = asyncio.Lock()

        return self.session_locks[session_id]

    async def update_session(self, session: SessionState) -> bool:
        """
        Update session state.

        Args:
            session: Updated SessionState

        Returns:
            True if updated, False if session not found
        """
        if session.session_id not in self.sessions:
            return False

        # Enforce limits before saving
        session.enforce_limits()

        session.revision += 1
        self.sessions[session.session_id] = session
        return True

    async def get_learn_receipt(self, session_id: str) -> Optional[dict[str, Any]]:
        """The receipt of this session's last learn, if one was recorded."""
        return self.learn_receipts.get(session_id)

    async def put_learn_receipt(self, session_id: str, receipt: dict[str, Any], ttl_seconds: int) -> bool:
        """Record a learn that happened (in memory, so it lives as long as the session)."""
        self.learn_receipts[session_id] = receipt
        return True

    async def delete_session(self, session_id: str) -> bool:
        """
        Delete a session and cleanup resources.

        Args:
            session_id: Session identifier

        Returns:
            True if deleted, False if not found
        """
        if session_id not in self.sessions:
            return False

        # Remove session
        del self.sessions[session_id]
        self.learn_receipts.pop(session_id, None)

        # Remove lock
        if session_id in self.session_locks:
            del self.session_locks[session_id]

        logger.info(f"Deleted session {session_id}")
        return True

    async def extend_session(self, session_id: str, ttl_seconds: int) -> bool:
        """
        Extend session expiration.

        Args:
            session_id: Session identifier
            ttl_seconds: New TTL from now

        Returns:
            True if extended, False if session not found
        """
        session = await self.get_session(session_id)
        if not session:
            return False

        session.expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        # The new TTL is also the sliding window for later accesses.
        session.ttl_seconds = ttl_seconds
        logger.info(f"Extended session {session_id}: TTL {ttl_seconds}s from now")
        return True

    async def cleanup_expired_sessions(self) -> int:
        """
        Remove all expired sessions.

        Returns:
            Number of sessions cleaned up
        """
        now = datetime.now(timezone.utc)
        expired_ids = [
            sid for sid, session in self.sessions.items()
            if session.expires_at < now
        ]

        for session_id in expired_ids:
            await self.delete_session(session_id)

        if expired_ids:
            logger.info(f"Cleaned up {len(expired_ids)} expired sessions")

        return len(expired_ids)

    async def _cleanup_loop(self):
        """Background task to periodically cleanup expired sessions"""
        while True:
            try:
                await asyncio.sleep(self._cleanup_interval)
                await self.cleanup_expired_sessions()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in cleanup loop: {e}")

    def get_active_session_count(self) -> int:
        """Get count of active (non-expired) sessions"""
        now = datetime.now(timezone.utc)
        return sum(
            1 for session in self.sessions.values()
            if session.expires_at > now
        )

    async def get_active_session_count_async(self) -> int:
        """Async version of get_active_session_count for compatibility with Redis manager"""
        return self.get_active_session_count()

    def get_session_stats(self) -> dict[str, Any]:
        """Get statistics about current sessions"""
        now = datetime.now(timezone.utc)
        active_sessions = [s for s in self.sessions.values() if s.expires_at > now]

        return {
            "total_sessions": len(self.sessions),
            "active_sessions": len(active_sessions),
            "expired_sessions": len(self.sessions) - len(active_sessions),
            "nodes_with_sessions": len({s.node_id for s in active_sessions if s.node_id}),
            "average_stm_size": sum(len(s.stm) for s in active_sessions) / max(len(active_sessions), 1),
            "total_stm_events": sum(len(s.stm) for s in active_sessions)
        }

    async def clear_session_stm(self, session_id: str) -> bool:
        """
        Clear the STM for a specific session.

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
        logger.info(f"Cleared STM for session {session_id}")
        return True

    async def shutdown(self):
        """Cleanup resources on shutdown"""
        if self._cleanup_task:
            self._cleanup_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._cleanup_task
            # Cleared, so a later create can start the loop again (the start
            # check is `if not self._cleanup_task`, and a cancelled task is truthy).
            self._cleanup_task = None

        # Clear all sessions
        self.sessions.clear()
        self.session_locks.clear()

        logger.info("SessionManager shutdown complete")


# Global session manager instance (singleton pattern)
_session_manager: Optional[SessionManager] = None


def get_session_manager() -> SessionManager:
    """Get or create the global session manager instance"""
    global _session_manager
    if _session_manager is None:
        logger.warning("No REDIS_URL: sessions are kept in this worker's memory only "
                       "(not shared between workers, lost on restart)")
        _session_manager = SessionManager()
    return _session_manager


async def cleanup_session_manager():
    """Cleanup the global session manager"""
    global _session_manager
    if _session_manager:
        await _session_manager.shutdown()
        _session_manager = None
