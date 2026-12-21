"""
Health and Status Endpoints

Handles system health checks and status reporting.
"""

import logging
import os
import time
from datetime import datetime, timezone

from fastapi import APIRouter

from kato import __version__
from kato.api.schemas.health import HealthResponse, StatusResponse
from kato.config.settings import redact_url
from kato.monitoring.monitor import get_monitor
from kato.monitoring.reports import (
    health_from,
    local_server_error_rate,
    processors_report,
    sessions_report,
)
from kato.sessions.redis_session_manager import RedisSessionManager

router = APIRouter(tags=["health"])
logger = logging.getLogger('kato.api.health')


@router.get("/status", response_model=StatusResponse)
async def get_system_status():
    """System status: sessions and processors of every worker.

    Sessions are counted in Redis, where every worker keeps them; processor
    counts are summed over the workers' monitor reports. The processor list and
    uptime_seconds are the answering worker's own: each worker keeps its own
    processor cache.
    """
    from kato.services.kato_fastapi import app_state

    session_manager = app_state.session_manager
    monitor = get_monitor()
    view = await monitor.view()
    worker = monitor.aggregator.worker if monitor.aggregator else f'local:{os.getpid()}'

    if isinstance(session_manager, RedisSessionManager):
        sessions = sessions_report(
            view,
            await session_manager.get_active_session_count_async(),
            backend="redis",
            redis_url=redact_url(session_manager.redis_url),
        )
    else:
        # Without Redis, sessions live in this worker's memory only.
        sessions = {**session_manager.get_session_stats(), "backend": "memory", "scope": "worker"}

    return {
        "status": "healthy",
        "base_processor_id": app_state.processor_manager.base_processor_id,
        "uptime_seconds": time.time() - app_state.startup_time,
        "sessions": sessions,
        "processors": processors_report(view, app_state.processor_manager.get_stats(), worker),
        "version": __version__
    }


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check with metrics integration"""
    from kato.services.kato_fastapi import app_state

    logger.debug("Health check endpoint called")
    try:
        # This worker's view: its latest resource and Redis memory samples and
        # its own requests. No Redis read, so the health check stays cheap and local.
        monitor = get_monitor()
        monitor.state.drain()
        status = health_from(
            {'cpu_percent': monitor.resources.get('kato_cpu_usage_percent'),
             'memory_percent': monitor.resources.get('kato_memory_usage_percent')},
            local_server_error_rate(monitor.state.counters),
            monitor.redis_memory,
        )
        aggregator = monitor.aggregator
        return {
            "status": status["status"],
            "processor_status": "healthy" if app_state.processor_manager else "unhealthy",
            "service_name": app_state.settings.service.service_name,
            "uptime_seconds": time.time() - app_state.startup_time,
            "worker_pid": os.getpid(),
            "issues": status["issues"],
            "metrics_collected": len(monitor.state.counters) + len(monitor.state.histograms),
            "last_collection": (aggregator.last_flush_at if aggregator and aggregator.last_flush_at
                                else app_state.startup_time),
            "active_sessions": await app_state.session_manager.get_active_session_count_async(),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return {
            "status": "unhealthy",
            "processor_status": "unknown",
            "service_name": app_state.settings.service.service_name,
            "uptime_seconds": time.time() - app_state.startup_time,
                "worker_pid": os.getpid(),
            "issues": [f"Health check error: {str(e)}"],
            "metrics_collected": 0,
            "last_collection": app_state.startup_time,
            "active_sessions": 0,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
