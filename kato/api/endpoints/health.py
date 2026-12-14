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
from kato.monitoring.monitor import get_monitor
from kato.monitoring.reports import health_from, local_server_error_rate

router = APIRouter(tags=["health"])
logger = logging.getLogger('kato.api.health')


@router.get("/status", response_model=StatusResponse)
async def get_system_status():
    """Get overall system status including session statistics"""
    from kato.services.kato_fastapi import app_state

    session_stats = app_state.session_manager.get_session_stats()
    processor_stats = app_state.processor_manager.get_stats()

    return {
        "status": "healthy",
        "base_processor_id": app_state.processor_manager.base_processor_id,
        "uptime_seconds": time.time() - app_state.startup_time,
        "sessions": session_stats,
        "processors": processor_stats,
        "version": __version__
    }


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check with metrics integration"""
    from kato.services.kato_fastapi import app_state

    logger.debug("Health check endpoint called")
    try:
        # This worker's view: its latest resource sample and its own requests.
        # No Redis read, so the health check stays cheap and local.
        monitor = get_monitor()
        monitor.state.drain()
        status = health_from(
            {'cpu_percent': monitor.resources.get('kato_cpu_usage_percent'),
             'memory_percent': monitor.resources.get('kato_memory_usage_percent')},
            local_server_error_rate(monitor.state.counters),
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
