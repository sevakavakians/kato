"""
Monitoring and Metrics Endpoints

The numbers are aggregated across every worker process (and pod) through Redis
(kato/monitoring), so any worker answers with the same totals: scope
"cluster". Without Redis a worker reports its own numbers: scope "worker".
"""

import logging
import os
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Response

from kato.api.schemas.monitoring import (
    CacheInvalidateResponse,
    CacheStatsResponse,
    ConcurrencyResponse,
    ConnectionPoolsResponse,
    DistributedSTMStatsResponse,
    MetricHistoryResponse,
    MetricsResponse,
    StatsResponse,
)
from kato.monitoring import recorder
from kato.monitoring.aggregator import pod_name
from kato.monitoring.monitor import get_monitor
from kato.monitoring.reports import (
    ERROR_RATE_WINDOW,
    SERIES,
    cache_stats_report,
    concurrency_report,
    health_from,
    metrics_report,
    pools_report,
    prometheus_text,
    series_report,
)

router = APIRouter(tags=["monitoring"])
logger = logging.getLogger('kato.api.monitoring')

# Per-process TTL cache for the /metrics response. kato-dashboard polls /metrics
# every few seconds from each open page; a short TTL collapses bursts.
_METRICS_CACHE_TTL = float(os.getenv('METRICS_CACHE_TTL_SECONDS', '5'))
_metrics_cache: dict = {"value": None, "expires_at": 0.0}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("/concurrency", response_model=ConcurrencyResponse)
async def get_concurrency_metrics():
    """
    Requests in flight and their peak, summed over every worker and per worker.

    Each worker reports its numbers at every monitor flush, so they are at most
    one flush interval old. uvicorn enforces the concurrency limit per worker,
    so the status follows the busiest worker. Without Redis the numbers are
    this worker's own (scope "worker").
    """
    from kato.services.kato_fastapi import (
        CONCURRENCY_CRITICAL_THRESHOLD,
        CONCURRENCY_LIMIT,
        CONCURRENCY_WARNING_THRESHOLD,
        WORKER_COUNT,
    )

    monitor = get_monitor()
    report = concurrency_report(await monitor.view(), CONCURRENCY_LIMIT,
                                CONCURRENCY_WARNING_THRESHOLD, CONCURRENCY_CRITICAL_THRESHOLD,
                                monitor.interval)
    workers = WORKER_COUNT
    return {
        **report,
        "limits": {
            "per_worker": CONCURRENCY_LIMIT,
            "warning_threshold": CONCURRENCY_WARNING_THRESHOLD,
            "critical_threshold": CONCURRENCY_CRITICAL_THRESHOLD,
            "total_capacity": CONCURRENCY_LIMIT * workers,
        },
        "configuration": {
            "workers": workers,
            "backlog": int(os.getenv('UVICORN_BACKLOG', '2048')),
            "max_requests": os.getenv('UVICORN_LIMIT_MAX_REQUESTS', 'unlimited'),
        },
        "recommendations": _get_concurrency_recommendations(
            report["current"]["busiest_worker"]["concurrent_requests"],
            report["peak"]["concurrent_requests"],
            CONCURRENCY_LIMIT,
            workers
        ),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


def _get_concurrency_recommendations(current: int, peak: int, limit: int, workers: int) -> list:
    """Recommendations from the busiest worker's requests in flight and the
    highest peak any worker reached, each against the per-worker limit."""
    recommendations = []

    def percent(n: int) -> int:
        return int(n / limit * 100) if limit > 0 else 0

    if peak >= limit * 0.95:
        recommendations.append({
            "level": "critical",
            "message": f"Peak concurrent requests on one worker ({peak}) exceeded 95% of the per-worker "
                      f"limit ({limit}). Increase --workers (currently {workers}) or --limit-concurrency "
                      f"(currently {limit})."
        })
    elif peak >= limit * 0.80:
        recommendations.append({
            "level": "warning",
            "message": f"Peak concurrent requests on one worker ({peak}) exceeded 80% of the per-worker "
                      f"limit ({limit}). Consider increasing --workers or --limit-concurrency for headroom."
        })

    if current >= limit * 0.90:
        recommendations.append({
            "level": "urgent",
            "message": f"The busiest worker is at {current} concurrent requests ({percent(current)}% of its "
                      f"limit). It is under heavy load; new requests to it may be dropped or time out."
        })

    if not recommendations:
        recommendations.append({
            "level": "info",
            "message": f"Concurrency is healthy. Peak {peak}/{limit} per worker ({percent(peak)}%)."
        })

    return recommendations


@router.get("/cache/stats", response_model=CacheStatsResponse)
async def get_cache_stats():
    """The in-process caches (hits, misses, reloads, evictions, entries) and the
    monitor's own health (live workers, flush failures, dropped events)."""
    monitor = get_monitor()
    view = await monitor.view()
    return {**cache_stats_report(view, monitor.interval), "timestamp": _now_iso()}


@router.post("/cache/invalidate", response_model=CacheInvalidateResponse)
async def invalidate_cache():
    """Clear every worker's symbol tables and session searchers.

    Raises the cluster's cache generation; each worker drops its caches at its
    next flush, within one flush interval. Without Redis, only this worker's.
    """
    monitor = get_monitor()
    if monitor.aggregator is None or monitor.aggregator.client() is None:
        dropped = monitor.invalidate_locally()
        return {"status": "applied", "scope": "worker", "generation": monitor.cache_generation,
                "entries_dropped": dropped, "applies_within_seconds": 0.0, "timestamp": _now_iso()}
    try:
        generation = await monitor.aggregator.bump_cache_generation()
    except Exception as e:
        logger.error(f"Cache invalidation failed: {e}")
        raise HTTPException(status_code=503, detail=f"Cache invalidation failed: {e}") from e
    return {"status": "scheduled", "scope": "cluster", "generation": generation,
            "applies_within_seconds": monitor.interval + 1.0, "timestamp": _now_iso()}


@router.get("/distributed-stm/stats", response_model=DistributedSTMStatsResponse)
async def get_distributed_stm_stats():
    """Distributed STM event log: every node stream this worker writes, and stm:global.

    Counters (events_published, publish_failures, ...) are per worker process;
    stream lengths are read from Redis and are the same from every worker.
    """
    from kato.services.kato_fastapi import app_state
    from kato.storage.redis_streams import (
        GLOBAL_STM_STREAM,
        distributed_stm_enabled,
        distributed_stm_managers,
        get_global_stream_length,
        global_stream_maxlen,
        stream_maxlen,
    )

    try:
        if not distributed_stm_enabled():
            return {
                "status": "disabled",
                "distributed_stm_enabled": False,
                "reason": "KATO_DISTRIBUTED_STM_ENABLED is false",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        nodes = {}
        if getattr(app_state, 'processor_manager', None):
            nodes = {pid: info.get('node_id')
                     for pid, info in app_state.processor_manager.processors.items()}

        streams = []
        for processor_id, manager in sorted(distributed_stm_managers().items()):
            stats = await manager.get_performance_stats()
            stats["node_id"] = nodes.get(processor_id)
            streams.append(stats)

        return {
            "status": "active" if streams else "idle",
            "distributed_stm_enabled": True,
            "performance_stats": {
                "streams": streams,
                "global_stream": {
                    "stream_key": GLOBAL_STM_STREAM,
                    "length": await get_global_stream_length(),
                    "maxlen": global_stream_maxlen(),
                },
                "config": {"maxlen": stream_maxlen(), "global_maxlen": global_stream_maxlen()},
                "worker_pid": os.getpid(),
            },
            "processor_info": {
                "total_active_processors": len(nodes),
                "processors_with_streams": len(streams),
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    except Exception as e:
        logger.error(f"Failed to get distributed STM stats: {e}")
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


async def _active_sessions(app_state) -> int:
    try:
        return int(await app_state.session_manager.get_active_session_count_async() or 0)
    except Exception as e:
        logger.warning(f"Failed to resolve active session count: {e}")
        return 0


async def _metrics(app_state, series_minutes: int) -> tuple[dict, dict]:
    monitor = get_monitor()
    view = await monitor.view(series_minutes=series_minutes)
    report = metrics_report(
        view, view.get('series'), monitor.resources,
        app_state.processor_manager.get_stats() if app_state.processor_manager else {},
        await _active_sessions(app_state), app_state.startup_time,
        local_redis_memory=monitor.redis_memory)
    return view, report


@router.get("/metrics", response_model=MetricsResponse)
async def get_comprehensive_metrics():
    """Requests, errors and latency (in total and per operation), store calls,
    caches, resources and processors, aggregated across workers."""
    from kato.services.kato_fastapi import app_state

    now = time.time()
    cached = _metrics_cache["value"]
    if cached is not None and now < _metrics_cache["expires_at"]:
        recorder.inc('cache', ('metrics_response', 'hit'))
        return cached
    recorder.inc('cache', ('metrics_response', 'miss'))

    _view, report = await _metrics(app_state, ERROR_RATE_WINDOW // 60)
    _metrics_cache["value"] = report
    _metrics_cache["expires_at"] = now + _METRICS_CACHE_TTL
    return report


@router.get("/metrics-prom", include_in_schema=False)
async def get_metrics_prometheus() -> Response:
    """This pod's numbers in Prometheus text format (one pod per scrape target)."""
    pod = pod_name()
    view = await get_monitor().view(pod=pod)
    if view['scope'] != 'worker':
        view['workers'] = {w: g for w, g in view['workers'].items() if w.startswith(pod + ':')}
    return Response(content=prometheus_text(view),
                    media_type="text/plain; version=0.0.4; charset=utf-8")


async def _series(minutes: int) -> list:
    monitor = get_monitor()
    if monitor.aggregator is not None:
        series = await monitor.aggregator.read_series(minutes)
        if series is not None:
            return series
    # No Redis: the only point is this worker's latest resource sample.
    return [(time.time(), {f'r|{k}': v for k, v in monitor.resources.items()})]


@router.get("/stats", response_model=StatsResponse)
async def get_stats(minutes: int = Query(10, ge=1, le=1440)):
    """Time series of the last N minutes (10 s points up to 60 minutes, 5 min
    points beyond), plus a summary."""
    from kato.services.kato_fastapi import app_state

    view, report = await _metrics(app_state, ERROR_RATE_WINDOW // 60)
    series = await _series(minutes)
    return {
        "time_range_minutes": minutes,
        "timestamp": time.time(),
        "scope": view['scope'],
        "processor_manager": report["processor_manager"],
        "current_status": {**health_from(report["resources"], report["performance"]["error_rate"],
                                         report["redis_memory"]),
                           "timestamp": _now_iso()},
        "time_series": series_report(series),
        "summary": {key: report[key] for key in ("sessions", "performance", "resources", "databases")},
    }


@router.get("/metrics/{metric_name}", response_model=MetricHistoryResponse)
async def get_specific_metric_history(metric_name: str, minutes: int = Query(10, ge=1, le=1440)):
    """One time series of the last N minutes, with its count, min, max and mean."""
    if metric_name not in SERIES:
        raise HTTPException(status_code=404, detail=f"Unknown metric '{metric_name}'. Known: {', '.join(SERIES)}")
    points = series_report(await _series(minutes), (metric_name,))[metric_name]
    if not points:
        raise HTTPException(status_code=404,
                            detail=f"No data available for metric '{metric_name}' in the last {minutes} minutes")
    values = [point["value"] for point in points]
    return {
        "metric_name": metric_name,
        "time_range_minutes": minutes,
        "timestamp": time.time(),
        "statistics": {"count": len(values), "min": min(values), "max": max(values),
                       "avg": sum(values) / len(values)},
        "data_points": points,
    }


@router.get("/connection-pools", response_model=ConnectionPoolsResponse)
async def connection_pools_status():
    """Connection health (this worker's checks), and pool use and calls in
    flight per store, summed over workers and per worker."""
    from kato.storage.connection_manager import get_connection_manager

    health = get_connection_manager().get_health_status()
    view = await get_monitor().view()
    return {
        "status": "healthy" if all(h["healthy"] for h in health.values()) else "degraded",
        "health": health,
        "pool_statistics": pools_report(view),
        "timestamp": _now_iso(),
    }
