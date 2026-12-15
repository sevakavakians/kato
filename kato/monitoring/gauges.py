"""Gauges a worker reports at each flush, and the cache drop for /cache/invalidate.

Each provider returns {labels: value} and must not raise for a missing piece:
a worker that has no ClickHouse client yet simply reports no ClickHouse pool.
"""

from __future__ import annotations

from typing import Any


def processor_gauges(processor_manager: Any) -> dict[tuple[str, ...], float]:
    if processor_manager is None:
        return {}
    return {('count',): len(processor_manager.processors),
            ('max',): processor_manager.max_processors}


def _pattern_processors(processor_manager: Any):
    if processor_manager is None:
        return
    for info in list(processor_manager.processors.values()):
        processor = info.get('processor')
        pattern_processor = getattr(processor, 'pattern_processor', None)
        if pattern_processor is not None:
            yield pattern_processor


def cache_entry_gauges(processor_manager: Any) -> dict[tuple[str, ...], float]:
    searchers = symbols = 0
    for pp in _pattern_processors(processor_manager):
        searchers += len(getattr(pp, '_session_searchers', ()))
        query_manager = getattr(pp, 'query_manager', None)
        symbols += len(getattr(query_manager, '_symbol_cache', ()) or ())
    processors = len(processor_manager.processors) if processor_manager is not None else 0
    return {('session_searcher',): searchers, ('symbol_table',): symbols,
            ('processor',): processors}


def drop_caches(processor_manager: Any) -> int:
    """Clear this worker's symbol tables and session searchers; returns entries dropped."""
    dropped = 0
    for pp in _pattern_processors(processor_manager):
        searchers = getattr(pp, '_session_searchers', None)
        if searchers is not None:
            dropped += len(searchers)
            searchers.clear()
        query_manager = getattr(pp, 'query_manager', None)
        if query_manager is not None:
            dropped += len(getattr(query_manager, '_symbol_cache', ()) or ())
            query_manager.invalidate_caches()
    return dropped


def _size(value: Any) -> int:
    if isinstance(value, int):
        return value
    try:
        return len(value)
    except TypeError:
        return 0


def _redis_pool(pool: Any, client: str, out: dict) -> None:
    if pool is None:
        return
    in_use = _size(getattr(pool, '_in_use_connections', ()))
    available = _size(getattr(pool, '_available_connections', ()))
    out[('redis', client, 'in_use')] = in_use
    out[('redis', client, 'idle')] = available
    out[('redis', client, 'open')] = in_use + available
    max_connections = getattr(pool, 'max_connections', None)
    if isinstance(max_connections, int):
        out[('redis', client, 'max')] = max_connections


def pool_gauges(session_manager: Any) -> dict[tuple[str, ...], float]:
    out: dict[tuple[str, ...], float] = {}
    try:
        from kato.storage.connection_manager import get_connection_manager
        manager = get_connection_manager()
    except Exception:
        manager = None
    data_client = getattr(manager, '_redis_client', None)
    _redis_pool(getattr(data_client, 'connection_pool', None), 'data', out)
    sessions_client = getattr(session_manager, 'redis_client', None)
    _redis_pool(getattr(sessions_client, 'connection_pool', None), 'sessions', out)

    # clickhouse-connect keeps its HTTP connections in a urllib3 PoolManager.
    clickhouse = getattr(manager, '_clickhouse_client', None)
    pools = getattr(getattr(clickhouse, 'http', None), 'pools', None)
    if pools is not None:
        opened = idle = maxsize = 0
        keys = list(pools.keys())
        for key in keys:
            pool = pools.get(key)
            if pool is None:
                continue
            opened += int(getattr(pool, 'num_connections', 0) or 0)
            # urllib3 keeps the pool's size on its queue of connection slots.
            queue = getattr(pool, 'pool', None)
            if queue is not None:
                idle += queue.qsize()
                maxsize += int(getattr(queue, 'maxsize', 0) or 0)
        out[('clickhouse', 'http', 'pools')] = len(keys)
        out[('clickhouse', 'http', 'opened')] = opened
        out[('clickhouse', 'http', 'idle_slots')] = idle
        out[('clickhouse', 'http', 'max')] = maxsize
    return out
