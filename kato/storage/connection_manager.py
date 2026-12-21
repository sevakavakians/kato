"""
Optimized connection pool manager for Redis, Qdrant, and ClickHouse.

This module provides a centralized, thread-safe connection manager that:
1. Reduces connection overhead through proper pooling
2. Implements connection health monitoring
3. Provides automatic failover and retry logic
4. Optimizes connection reuse across the application
"""

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import redis

try:
    from qdrant_client import QdrantClient
    QDRANT_AVAILABLE = True
except ImportError:
    QdrantClient = None
    QDRANT_AVAILABLE = False

try:
    import clickhouse_connect
    CLICKHOUSE_AVAILABLE = True
except ImportError:
    clickhouse_connect = None
    CLICKHOUSE_AVAILABLE = False

from kato.config.settings import get_settings, redis_socket_options
from kato.monitoring.instrument import instrument_clickhouse, instrument_redis

logger = logging.getLogger('kato.storage.connection-manager')


@dataclass
class ConnectionHealth:
    """Health status of a database connection."""
    is_healthy: bool = False
    last_check: float = field(default_factory=time.time)
    error_count: int = 0
    last_error: str | None = None
    response_time_ms: float | None = None


@dataclass
class PoolStats:
    """Connection pool statistics."""
    active_connections: int = 0
    idle_connections: int = 0
    total_connections: int = 0
    failed_connections: int = 0
    peak_connections: int = 0
    avg_response_time_ms: float = 0.0


class OptimizedConnectionManager:
    """
    Centralized connection manager with optimized pooling and health monitoring.

    Features:
    - Single instance pattern for connection reuse
    - Health monitoring with automatic recovery
    - Connection pool statistics and monitoring
    - Thread-safe operations
    - Automatic connection warming
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        """Singleton pattern to ensure connection reuse."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if hasattr(self, '_initialized'):
            return

        self._initialized = True
        self.settings = get_settings()

        # Connection instances
        self._redis_client: redis.Redis | None = None
        self._qdrant_client: QdrantClient | None = None
        self._clickhouse_client: Any | None = None

        # Connection state tracking
        self._connections_closed = False

        # Health monitoring
        self._health_status: dict[str, ConnectionHealth] = {
            'redis': ConnectionHealth(),
            'qdrant': ConnectionHealth(),
            'clickhouse': ConnectionHealth()
        }

        # Pool statistics
        self._pool_stats: dict[str, PoolStats] = {
            'redis': PoolStats(),
            'qdrant': PoolStats(),
            'clickhouse': PoolStats()
        }

        # Connection locks for thread safety
        self._connection_locks = {
            'redis': threading.RLock(),
            'qdrant': threading.RLock(),
            'clickhouse': threading.RLock()
        }

        # Health check configuration
        self.health_check_interval = 30  # seconds
        self.max_retries = 3
        self.retry_delay = 1.0  # seconds

        logger.info("OptimizedConnectionManager initialized")

    @property
    def redis(self) -> redis.Redis | None:
        """Get optimized Redis client with connection pooling."""
        if not self.settings.database.redis_enabled:
            return None

        with self._connection_locks['redis']:
            if self._connections_closed:
                logger.warning("Attempting to use Redis connection after close_all_connections() was called")
                raise RuntimeError("Cannot use closed connection manager. Connection was explicitly closed.")

            if self._redis_client is None:
                self._create_redis_connection()

            # Health check if needed
            if self._should_health_check('redis'):
                self._check_redis_health()

            return self._redis_client

    @property
    def qdrant(self) -> QdrantClient | None:
        """Get optimized Qdrant client."""
        if not QDRANT_AVAILABLE:
            return None

        with self._connection_locks['qdrant']:
            if self._connections_closed:
                logger.warning("Attempting to use Qdrant connection after close_all_connections() was called")
                raise RuntimeError("Cannot use closed connection manager. Connection was explicitly closed.")

            if self._qdrant_client is None:
                self._create_qdrant_connection()

            # Health check if needed
            if self._should_health_check('qdrant'):
                self._check_qdrant_health()

            return self._qdrant_client

    def _create_redis_connection(self) -> None:
        """Create optimized Redis connection with advanced pooling."""
        try:
            start_time = time.time()

            # Enhanced Redis connection pool
            # Use Redis URL if available, otherwise fall back to host/port
            # Use the redis_url property which handles REDIS_TLS upgrade
            redis_url = self.settings.database.redis_url
            if redis_url:
                self._redis_client = redis.from_url(
                    redis_url,
                    max_connections=self.settings.performance.connection_pool_size,
                    retry_on_timeout=True,
                    socket_keepalive=True,
                    socket_keepalive_options={},
                    health_check_interval=30,
                    decode_responses=True,
                    encoding='utf-8',
                    **redis_socket_options(),
                )
            elif self.settings.database.redis_host:
                # Fall back to host/port configuration
                pool_config = {
                    'host': self.settings.database.redis_host,
                    'port': self.settings.database.redis_port,
                    'db': 0,
                    'max_connections': self.settings.performance.connection_pool_size,
                    'retry_on_timeout': True,
                    'socket_keepalive': True,
                    'socket_keepalive_options': {},
                    'health_check_interval': 30,
                    'decode_responses': True,
                    'encoding': 'utf-8'
                }
                if getattr(self.settings.database, 'REDIS_TLS', False):
                    pool_config['ssl'] = True
                connection_pool = redis.ConnectionPool(**pool_config)
                self._redis_client = redis.Redis(connection_pool=connection_pool)
            else:
                # Default Redis connection
                self._redis_client = redis.Redis(
                    host='localhost',
                    port=6379,
                    decode_responses=True
                )

            # Count, time and fail-count every command (kato/monitoring).
            instrument_redis(self._redis_client, 'data')

            # Warm up the connection
            self._redis_client.ping()

            response_time = (time.time() - start_time) * 1000
            self._health_status['redis'] = ConnectionHealth(
                is_healthy=True,
                last_check=time.time(),
                response_time_ms=response_time
            )

            logger.info(f"Redis connection established (response: {response_time:.1f}ms)")

        except Exception as e:
            self._health_status['redis'] = ConnectionHealth(
                is_healthy=False,
                last_check=time.time(),
                error_count=self._health_status['redis'].error_count + 1,
                last_error=str(e)
            )
            logger.error(f"Failed to create Redis connection: {e}")
            raise

    def _create_qdrant_connection(self) -> None:
        """Create optimized Qdrant connection."""
        if not QDRANT_AVAILABLE:
            logger.warning("Qdrant client not available")
            return

        try:
            start_time = time.time()

            client_config = {
                'host': self.settings.database.qdrant_host,
                'port': self.settings.database.qdrant_port,
                'grpc_port': self.settings.database.qdrant_grpc_port,
                'prefer_grpc': True,
                'timeout': 10,
                'https': getattr(self.settings.database, 'QDRANT_HTTPS', False),
            }

            # Add API key if configured
            qdrant_api_key = getattr(self.settings.database, 'QDRANT_API_KEY', None)
            if qdrant_api_key:
                client_config['api_key'] = qdrant_api_key

            self._qdrant_client = QdrantClient(**client_config)

            # Test the connection
            self._qdrant_client.get_collections()

            response_time = (time.time() - start_time) * 1000
            self._health_status['qdrant'] = ConnectionHealth(
                is_healthy=True,
                last_check=time.time(),
                response_time_ms=response_time
            )

            logger.info(f"Qdrant connection established (response: {response_time:.1f}ms)")

        except Exception as e:
            self._health_status['qdrant'] = ConnectionHealth(
                is_healthy=False,
                last_check=time.time(),
                error_count=self._health_status['qdrant'].error_count + 1,
                last_error=str(e)
            )
            logger.error(f"Failed to create Qdrant connection: {e}")
            raise

    @property
    def clickhouse(self) -> Any | None:
        """Get optimized ClickHouse client."""
        if not CLICKHOUSE_AVAILABLE:
            return None

        with self._connection_locks['clickhouse']:
            if self._connections_closed:
                logger.warning("Attempting to use ClickHouse connection after close_all_connections() was called")
                raise RuntimeError("Cannot use closed connection manager. Connection was explicitly closed.")

            if self._clickhouse_client is None:
                self._create_clickhouse_connection()

            # Health check if needed
            if self._should_health_check('clickhouse'):
                self._check_clickhouse_health()

            return self._clickhouse_client

    def build_clickhouse_client(self, name: str = 'data',
                                send_receive_timeout: float | None = None) -> Any | None:
        """Build a brand-new ClickHouse client, outside the shared one.

        Built without a ClickHouse session, so one client accepts concurrent
        queries from several threads: the shared client at `.clickhouse` is
        queried from the event loop and from the threads predictions run on.
        With a session (clickhouse-connect's default) it refuses a second query
        while one is in flight: "Attempt to execute concurrent queries within
        the same session." KATO keeps no session state -- no SET, no temporary
        tables; every setting is passed per query -- so nothing needs one.
        clickhouse-connect's own async client is built the same way, for the
        same reason.

        A caller that wants a client of its own (the purge) can still build one
        here. Close it when done. `name` labels its calls in the monitoring
        numbers (store_calls{store="clickhouse", client=name}).
        `send_receive_timeout` overrides the server setting (CLICKHOUSE request
        timeout) for this client, as the bounded drain does.
        """
        if not CLICKHOUSE_AVAILABLE:
            logger.warning("ClickHouse client not available")
            return None

        database = self.settings.database
        return instrument_clickhouse(clickhouse_connect.get_client(
            host=getattr(database, 'clickhouse_host', 'localhost'),
            port=getattr(database, 'clickhouse_port', 8123),
            database=getattr(database, 'clickhouse_db', 'default'),
            username=getattr(database, 'CLICKHOUSE_USER', 'default'),
            password=getattr(database, 'CLICKHOUSE_PASSWORD', '') or '',
            secure=getattr(database, 'CLICKHOUSE_SECURE', False),
            connect_timeout=10,
            send_receive_timeout=(self.settings.performance.request_timeout
                                  if send_receive_timeout is None else send_receive_timeout),
            compress=True,  # Enable compression for better network performance
            # No session, so threads can query one client concurrently. See above.
            autogenerate_session_id=False,
        ), name)

    def _create_clickhouse_connection(self) -> None:
        """Create optimized ClickHouse connection."""
        if not CLICKHOUSE_AVAILABLE:
            logger.warning("ClickHouse client not available")
            return

        try:
            start_time = time.time()

            # Host, port, database, credentials and TLS all come from config; see
            # build_clickhouse_client, which is shared with callers that need a
            # client of their own.
            self._clickhouse_client = self.build_clickhouse_client()

            # Test the connection (result deliberately discarded)
            self._clickhouse_client.command('SELECT 1')

            response_time = (time.time() - start_time) * 1000
            self._health_status['clickhouse'] = ConnectionHealth(
                is_healthy=True,
                last_check=time.time(),
                response_time_ms=response_time
            )

            logger.info(f"ClickHouse connection established (response: {response_time:.1f}ms)")

        except Exception as e:
            self._health_status['clickhouse'] = ConnectionHealth(
                is_healthy=False,
                last_check=time.time(),
                error_count=self._health_status['clickhouse'].error_count + 1,
                last_error=str(e)
            )
            logger.error(f"Failed to create ClickHouse connection: {e}")
            raise

    def _should_health_check(self, service: str) -> bool:
        """Determine if a health check is needed for the service."""
        health = self._health_status[service]
        return (time.time() - health.last_check) > self.health_check_interval

    def _check_redis_health(self) -> None:
        """Perform Redis health check."""
        try:
            # Initialize connection if not exists
            if self._redis_client is None:
                self._create_redis_connection()

            start_time = time.time()
            self._redis_client.ping()
            response_time = (time.time() - start_time) * 1000

            self._health_status['redis'] = ConnectionHealth(
                is_healthy=True,
                last_check=time.time(),
                response_time_ms=response_time
            )

        except Exception as e:
            self._health_status['redis'].is_healthy = False
            self._health_status['redis'].last_check = time.time()
            self._health_status['redis'].error_count += 1
            self._health_status['redis'].last_error = str(e)

            logger.warning(f"Redis health check failed: {e}")

    def _check_qdrant_health(self) -> None:
        """Perform Qdrant health check."""
        try:
            # Initialize connection if not exists
            if self._qdrant_client is None:
                self._create_qdrant_connection()

            start_time = time.time()
            self._qdrant_client.get_collections()
            response_time = (time.time() - start_time) * 1000

            self._health_status['qdrant'] = ConnectionHealth(
                is_healthy=True,
                last_check=time.time(),
                response_time_ms=response_time
            )

        except Exception as e:
            self._health_status['qdrant'].is_healthy = False
            self._health_status['qdrant'].last_check = time.time()
            self._health_status['qdrant'].error_count += 1
            self._health_status['qdrant'].last_error = str(e)

            logger.warning(f"Qdrant health check failed: {e}")

    def _check_clickhouse_health(self) -> None:
        """Perform ClickHouse health check."""
        try:
            # Initialize connection if not exists
            if self._clickhouse_client is None:
                self._create_clickhouse_connection()

            start_time = time.time()
            self._clickhouse_client.command('SELECT 1')
            response_time = (time.time() - start_time) * 1000

            self._health_status['clickhouse'] = ConnectionHealth(
                is_healthy=True,
                last_check=time.time(),
                response_time_ms=response_time
            )

        except Exception as e:
            self._health_status['clickhouse'].is_healthy = False
            self._health_status['clickhouse'].last_check = time.time()
            self._health_status['clickhouse'].error_count += 1
            self._health_status['clickhouse'].last_error = str(e)

            logger.warning(f"ClickHouse health check failed: {e}")

    def get_health_status(self) -> dict[str, dict[str, Any]]:
        """Get health status of all connections."""
        return {
            service: {
                'healthy': health.is_healthy,
                'last_check': health.last_check,
                'error_count': health.error_count,
                'last_error': health.last_error,
                'response_time_ms': health.response_time_ms
            }
            for service, health in self._health_status.items()
        }

    def get_pool_stats(self) -> dict[str, dict[str, Any]]:
        """Get connection pool statistics."""
        stats = {}

        # Redis pool stats
        if self._redis_client:
            try:
                pool = self._redis_client.connection_pool
                stats['redis'] = {
                    'type': 'redis',
                    'max_connections': pool.max_connections,
                    'created_connections': len(pool._created_connections),
                    'available_connections': len(pool._available_connections),
                    'in_use_connections': len(pool._in_use_connections),
                    'status': 'connected' if self._health_status['redis'].is_healthy else 'disconnected'
                }
            except Exception:
                stats['redis'] = {'type': 'redis', 'status': 'error'}

        # Qdrant stats
        if self._qdrant_client:
            stats['qdrant'] = {
                'type': 'qdrant',
                'status': 'connected' if self._health_status['qdrant'].is_healthy else 'disconnected'
            }

        # ClickHouse stats
        if self._clickhouse_client:
            stats['clickhouse'] = {
                'type': 'clickhouse',
                'status': 'connected' if self._health_status['clickhouse'].is_healthy else 'disconnected'
            }

        return stats

    def force_health_check(self) -> None:
        """Force immediate health check for all services."""
        logger.info("Performing forced health check for all services")
        try:
            self._check_redis_health()
        except Exception as e:
            logger.warning(f"Redis health check failed: {e}")

        try:
            self._check_qdrant_health()
        except Exception as e:
            logger.warning(f"Qdrant health check failed: {e}")

        try:
            self._check_clickhouse_health()
        except Exception as e:
            logger.warning(f"ClickHouse health check failed: {e}")

    def close_all_connections(self) -> None:
        """Close all database connections gracefully."""
        if self._connections_closed:
            logger.warning("close_all_connections() called but connections already closed")
            return

        logger.info("Closing all database connections...")

        # Close Redis
        if self._redis_client:
            try:
                self._redis_client.close()
                logger.info("Redis connection closed")
            except Exception as e:
                logger.error(f"Error closing Redis connection: {e}")
            finally:
                self._redis_client = None

        # Close Qdrant
        if self._qdrant_client:
            try:
                self._qdrant_client.close()
                logger.info("Qdrant connection closed")
            except Exception as e:
                logger.error(f"Error closing Qdrant connection: {e}")
            finally:
                self._qdrant_client = None

        # Close ClickHouse
        if self._clickhouse_client:
            try:
                self._clickhouse_client.close()
                logger.info("ClickHouse connection closed")
            except Exception as e:
                logger.error(f"Error closing ClickHouse connection: {e}")
            finally:
                self._clickhouse_client = None

        # Reset health status
        for service in self._health_status:
            self._health_status[service] = ConnectionHealth()

        # Mark connections as closed to prevent reuse
        self._connections_closed = True
        logger.warning("Connection manager marked as closed - no further connections will be allowed")


# Global connection manager instance
_connection_manager: OptimizedConnectionManager | None = None
_manager_lock = threading.Lock()


def get_connection_manager() -> OptimizedConnectionManager:
    """Get the global connection manager instance."""
    global _connection_manager
    if _connection_manager is None:
        with _manager_lock:
            if _connection_manager is None:
                _connection_manager = OptimizedConnectionManager()
    return _connection_manager


# Convenience functions for backward compatibility
def get_redis_client() -> redis.Redis | None:
    """Get optimized Redis client."""
    return get_connection_manager().redis


def get_qdrant_client() -> QdrantClient | None:
    """Get optimized Qdrant client."""
    return get_connection_manager().qdrant


def get_clickhouse_client() -> Any | None:
    """Get optimized ClickHouse client."""
    return get_connection_manager().clickhouse
