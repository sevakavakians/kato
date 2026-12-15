"""
Distributed STM event log on Redis Streams.

Each node (kb_id) has an ordered, bounded log of the STM operations applied to
its sessions -- observations, learns, auto-learns, clears -- at
``stm:events:<kb_id>``, and every node's events also go to ``stm:global`` for
one global order. Any KATO instance or worker can read them: replay a node's
recent STM history (``get_distributed_stm_state``), or consume them through the
node's consumer group (``consume_stm_events``).

Session STM itself lives in the session record, which every worker shares; this
log is a record of what happened to it, not the source of truth. Events are
published only after the session save they describe has succeeded.

Bounded: both streams are trimmed on every write (``XADD MAXLEN ~``) to
``KATO_DISTRIBUTED_STM_MAXLEN`` (per node) and
``KATO_DISTRIBUTED_STM_GLOBAL_MAXLEN`` (global) entries, default 1000 each.
Set ``KATO_DISTRIBUTED_STM_ENABLED=false`` to turn the log off.
"""

import json
import logging
import os
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any

from kato.config.settings import redis_socket_options
from kato.monitoring.instrument import instrument_redis

try:
    import redis.asyncio as redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

logger = logging.getLogger(__name__)

GLOBAL_STM_STREAM = "stm:global"
DEFAULT_MAXLEN = 1000


def stm_stream_key(processor_id: str) -> str:
    """The per-node STM event stream."""
    return f"stm:events:{processor_id}"


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning(f"{name}={raw!r} is not an integer; using {default}")
        return default
    if value < 1:
        logger.warning(f"{name}={value} must be at least 1; using {default}")
        return default
    return value


def stream_maxlen() -> int:
    """Approximate cap on each node's stream (KATO_DISTRIBUTED_STM_MAXLEN)."""
    return _int_env("KATO_DISTRIBUTED_STM_MAXLEN", DEFAULT_MAXLEN)


def global_stream_maxlen() -> int:
    """Approximate cap on stm:global (KATO_DISTRIBUTED_STM_GLOBAL_MAXLEN)."""
    return _int_env("KATO_DISTRIBUTED_STM_GLOBAL_MAXLEN", DEFAULT_MAXLEN)


def distributed_stm_enabled() -> bool:
    return os.environ.get("KATO_DISTRIBUTED_STM_ENABLED", "true").lower() not in {"false", "0", "no"}


class STMEventType(Enum):
    """Types of STM events for Redis Streams."""
    OBSERVE = "observe"
    CLEAR = "clear"
    LEARN = "learn"
    AUTOLEARN = "autolearn"
    # Reserved. Events are published only after the session save they describe,
    # so there is nothing to roll back today.
    ROLLBACK = "rollback"


@dataclass
class STMEvent:
    """STM event data structure for Redis Streams."""
    event_type: STMEventType
    processor_id: str
    timestamp: float
    data: dict[str, Any]
    sequence_id: str | None = None

    def to_dict(self) -> dict[str, str]:
        """Convert to Redis Stream format (all string values)."""
        return {
            'event_type': self.event_type.value,
            'processor_id': self.processor_id,
            'timestamp': str(self.timestamp),
            'data': json.dumps(self.data),
            'sequence_id': self.sequence_id or ''
        }

    @classmethod
    def from_dict(cls, data: dict[str, str]) -> 'STMEvent':
        """Create from Redis Stream data."""
        return cls(
            event_type=STMEventType(data['event_type']),
            processor_id=data['processor_id'],
            timestamp=float(data['timestamp']),
            data=json.loads(data['data']),
            sequence_id=data['sequence_id'] if data['sequence_id'] else None
        )


class DistributedSTMManager:
    """The STM event log of one node (processor_id = kb_id)."""

    def __init__(self, processor_id: str, redis_url: str = "redis://localhost:6379",
                 client: Any = None):
        """
        Args:
            processor_id: The node's kb_id.
            redis_url: Redis connection URL (used only when no client is given).
            client: A shared redis.asyncio client. Managers in one process share
                one client and its connection pool.
        """
        self.processor_id = processor_id
        self.redis_url = redis_url
        self.redis = client
        self._owns_client = client is None

        # Stream configuration
        self.stm_stream_key = stm_stream_key(processor_id)
        self.global_stm_stream = GLOBAL_STM_STREAM
        self.consumer_group = f"stm_group_{processor_id}"
        self.consumer_name = f"consumer_{processor_id}_{os.getpid()}_{int(time.time())}"

        # Counters for this worker process.
        self.stats = {
            "events_published": 0,
            "publish_failures": 0,
            "events_consumed": 0,
            "sync_operations": 0,
        }

    async def initialize(self) -> bool:
        """Connect (unless given a shared client) and create the consumer group."""
        if not REDIS_AVAILABLE:
            logger.warning("redis.asyncio not available, distributed STM disabled")
            return False

        try:
            if self.redis is None:
                self.redis = await redis.from_url(
                    self.redis_url,
                    max_connections=20,
                    retry_on_timeout=True,
                    health_check_interval=30,
                    **redis_socket_options(),
                )
                instrument_redis(self.redis, 'streams')
                await self.redis.ping()

            # Create consumer group if it doesn't exist
            try:
                await self.redis.xgroup_create(
                    self.stm_stream_key,
                    self.consumer_group,
                    id="0",
                    mkstream=True
                )
            except Exception as e:
                # Group may already exist
                if "BUSYGROUP" not in str(e):
                    logger.warning(f"Failed to create consumer group: {e}")

            logger.info(f"DistributedSTMManager initialized for processor {self.processor_id}")
            return True

        except Exception as e:
            logger.error(f"Failed to initialize distributed STM: {e}")
            return False

    async def publish_stm_event(self, event_type: STMEventType, data: dict[str, Any],
                                sequence_id: str | None = None,
                                global_only: bool = False) -> bool:
        """
        Append an event to this node's stream and to stm:global, trimming both.

        Args:
            event_type: Type of STM event
            data: Event data
            sequence_id: Optional sequence identifier for grouping
            global_only: Write only to stm:global (e.g. the CLEAR that follows
                deleting this node's stream).

        Returns:
            True if event published successfully
        """
        if not self.redis:
            return False

        try:
            event = STMEvent(
                event_type=event_type,
                processor_id=self.processor_id,
                timestamp=time.time(),
                data=data,
                sequence_id=sequence_id
            )
            fields = event.to_dict()
            async with self.redis.pipeline(transaction=False) as pipe:
                if not global_only:
                    pipe.xadd(self.stm_stream_key, fields, maxlen=stream_maxlen(), approximate=True)
                pipe.xadd(self.global_stm_stream, fields, maxlen=global_stream_maxlen(), approximate=True)
                await pipe.execute()

            self.stats["events_published"] += 1
            logger.debug(f"Published STM event: {event_type.value}")
            return True

        except Exception as e:
            self.stats["publish_failures"] += 1
            logger.warning(f"Failed to publish STM event: {e}")
            return False

    async def observe_distributed(self, observation: dict[str, Any], *,
                                  session_id: str | None = None,
                                  unique_id: str | None = None,
                                  symbols: list[str] | None = None) -> bool:
        """
        Record an observation that was added to a session's STM.

        Args:
            observation: Observation data with strings, vectors, emotives
            session_id: The session whose STM it went into.
            unique_id: The observation's id, as returned to the client.
            symbols: The event appended to the STM (including VCTR| names).

        Returns:
            True if the event was published
        """
        event_data = {
            "strings": observation.get("strings", []),
            "vectors": observation.get("vectors", []),
            "emotives": observation.get("emotives", {}),
            "timestamp": time.time(),
        }
        if session_id is not None:
            event_data["session_id"] = session_id
        if unique_id is not None:
            event_data["unique_id"] = unique_id
        if symbols is not None:
            event_data["symbols"] = symbols
        return await self.publish_stm_event(STMEventType.OBSERVE, event_data)

    async def clear_stm_distributed(self, *, session_id: str | None = None,
                                    scope: str = "stm", global_only: bool = False) -> bool:
        """Record that a session's STM was cleared (scope 'all': the node's memory too)."""
        event_data: dict[str, Any] = {"scope": scope}
        if session_id is not None:
            event_data["session_id"] = session_id
        return await self.publish_stm_event(STMEventType.CLEAR, event_data, global_only=global_only)

    async def learn_distributed(self, *, pattern_name: str | None, events_learned: int,
                                session_id: str | None = None) -> bool:
        """Record a learn from a session's STM (which empties it)."""
        event_data: dict[str, Any] = {"pattern_name": pattern_name, "events_learned": events_learned}
        if session_id is not None:
            event_data["session_id"] = session_id
        return await self.publish_stm_event(STMEventType.LEARN, event_data)

    async def trigger_autolearn_distributed(self, pattern_data: list[list[str]] | None = None, *,
                                            pattern_name: str | None = None,
                                            session_id: str | None = None,
                                            stm_mode: str | None = None,
                                            kept_events: int | None = None) -> bool:
        """Record an auto-learn triggered by an observation.

        kept_events: how many events the STM kept afterwards (ROLLING mode);
        0 or None means the STM was cleared.
        """
        event_data: dict[str, Any] = {
            "pattern_name": pattern_name,
            "stm_mode": stm_mode,
            "kept_events": kept_events or 0,
        }
        if pattern_data is not None:
            event_data["pattern_data"] = pattern_data
            event_data["max_pattern_length"] = len(pattern_data)
        if session_id is not None:
            event_data["session_id"] = session_id
        return await self.publish_stm_event(STMEventType.AUTOLEARN, event_data)

    async def consume_stm_events(self, count: int = 10, block: int = 1000) -> list[STMEvent]:
        """
        Consume STM events from Redis Stream.

        Args:
            count: Maximum number of events to consume
            block: Block time in milliseconds

        Returns:
            List of consumed STM events
        """
        if not self.redis:
            return []

        try:
            # Read from consumer group
            streams = await self.redis.xreadgroup(
                self.consumer_group,
                self.consumer_name,
                {self.stm_stream_key: ">"},
                count=count,
                block=block
            )

            events = []
            for _stream_name, messages in streams:
                for msg_id, fields in messages:
                    try:
                        event = STMEvent.from_dict(fields)
                        events.append(event)

                        # Acknowledge message
                        await self.redis.xack(self.stm_stream_key, self.consumer_group, msg_id)

                        self.stats["events_consumed"] += 1

                    except Exception as e:
                        logger.warning(f"Failed to parse STM event {msg_id}: {e}")

            return events

        except Exception as e:
            if "NOGROUP" in str(e):
                # Recreate consumer group
                await self.initialize()
                return []
            logger.warning(f"Failed to consume STM events: {e}")
            return []

    async def get_distributed_stm_state(self, session_id: str | None = None) -> list[list[str]]:
        """
        Rebuild an STM from this node's recent events.

        Replays the bounded stream: an observation appends its event, a learn
        or clear empties the STM, an auto-learn empties it or keeps its last
        `kept_events` events. With session_id, only that session's events are
        replayed; without, every session on the node is replayed as one STM.

        Returns:
            STM as a list of events (each a list of symbols)
        """
        if not self.redis:
            return []
        try:
            entries = await self.redis.xrange(self.stm_stream_key, count=stream_maxlen())
        except Exception as e:
            logger.warning(f"Failed to read distributed STM events: {e}")
            return []

        stm_state: list[list[str]] = []
        for msg_id, fields in entries:
            try:
                event = STMEvent.from_dict(fields)
            except Exception as e:
                logger.warning(f"Failed to process event {msg_id}: {e}")
                continue
            if session_id is not None and event.data.get("session_id") not in (None, session_id):
                continue
            if event.event_type == STMEventType.OBSERVE:
                symbols = event.data.get("symbols") or event.data.get("strings", [])
                if symbols:
                    stm_state.append(list(symbols))
            elif event.event_type in (STMEventType.CLEAR, STMEventType.LEARN):
                stm_state.clear()
            elif event.event_type == STMEventType.AUTOLEARN:
                kept = int(event.data.get("kept_events") or 0)
                stm_state = stm_state[-kept:] if kept > 0 else []
        return stm_state

    async def sync_with_distributed_stm(self, session_id: str | None = None) -> list[list[str]]:
        """Rebuild the STM from the log (see get_distributed_stm_state) and count the sync."""
        state = await self.get_distributed_stm_state(session_id)
        self.stats["sync_operations"] += 1
        logger.debug(f"Synchronized STM with {len(state)} events")
        return state

    async def cleanup_old_events(self, max_age_seconds: int = 3600) -> int:
        """
        Drop events older than max_age_seconds from this node's stream.

        Args:
            max_age_seconds: Maximum age of events to keep

        Returns:
            Number of events removed
        """
        if not self.redis:
            return 0

        try:
            cutoff_time = int((time.time() - max_age_seconds) * 1000)
            removed = await self.redis.xtrim(self.stm_stream_key, minid=f"{cutoff_time}-0")
            logger.debug(f"Cleaned up {removed} old STM events")
            return removed

        except Exception as e:
            logger.warning(f"Failed to cleanup old events: {e}")
            return 0

    async def stream_length(self) -> int | None:
        """XLEN of this node's stream, or None if Redis cannot answer."""
        if not self.redis:
            return None
        try:
            return int(await self.redis.xlen(self.stm_stream_key))
        except Exception as e:
            logger.debug(f"Could not read the length of {self.stm_stream_key}: {e}")
            return None

    async def get_performance_stats(self) -> dict[str, Any]:
        """This worker's counters for the node, plus the stream's length."""
        stats: dict[str, Any] = dict(self.stats)
        stats["processor_id"] = self.processor_id
        stats["stream_key"] = self.stm_stream_key
        stats["stream_length"] = await self.stream_length()
        stats["maxlen"] = stream_maxlen()
        return stats

    async def close(self):
        """Close the client if this manager owns it (a shared client is closed
        by cleanup_distributed_stm).

        aclose(), not close(): redis-py deprecated the async close() in 5.0.1.
        """
        if self.redis and self._owns_client:
            await self.redis.aclose()
        self.redis = None


# One manager per node in this process, sharing one client.
_managers: dict[str, DistributedSTMManager] = {}
_shared_client: Any = None


async def _get_shared_client() -> Any:
    global _shared_client
    if _shared_client is None:
        redis_url = os.environ.get('REDIS_URL', 'redis://localhost:6379')
        client = redis.from_url(
            redis_url,
            max_connections=20,
            retry_on_timeout=True,
            health_check_interval=30,
            client_name='kato-dstm',
            **redis_socket_options(),
        )
        instrument_redis(client, 'streams')
        await client.ping()
        _shared_client = client
    return _shared_client


async def get_distributed_stm_manager(processor_id: str) -> DistributedSTMManager | None:
    """The STM event log of node `processor_id`, or None when disabled or unavailable."""
    if not distributed_stm_enabled() or not REDIS_AVAILABLE:
        return None

    manager = _managers.get(processor_id)
    if manager is not None:
        return manager

    try:
        client = await _get_shared_client()
    except Exception as e:
        logger.error(f"Failed to connect the distributed STM log to Redis: {e}")
        return None

    # Two coroutines racing here may both build a manager; the second wins the
    # dict slot and the first is discarded. Harmless: creating the consumer
    # group twice is already tolerated (BUSYGROUP). No lock.
    manager = DistributedSTMManager(processor_id, client=client)
    if not await manager.initialize():
        logger.error("Failed to initialize distributed STM manager")
        return None
    return _managers.setdefault(processor_id, manager)


def release_distributed_stm_manager(processor_id: str) -> None:
    """Forget a node's manager (its processor left this worker's cache). The
    stream itself is kept: other workers may still be using the node."""
    _managers.pop(processor_id, None)


def distributed_stm_managers() -> dict[str, DistributedSTMManager]:
    """This process's managers, by processor_id."""
    return dict(_managers)


async def get_global_stream_length() -> int | None:
    if _shared_client is None:
        return None
    try:
        return int(await _shared_client.xlen(GLOBAL_STM_STREAM))
    except Exception:
        return None


async def cleanup_distributed_stm():
    """Drop every manager and close the shared client (process shutdown)."""
    global _shared_client
    _managers.clear()
    client, _shared_client = _shared_client, None
    if client is not None:
        await client.aclose()
