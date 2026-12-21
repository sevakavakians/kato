"""Monitoring endpoint response models."""

from typing import Any, Dict, List

from pydantic import BaseModel


class ConcurrencyResponse(BaseModel):
    status: str
    scope: str  # "cluster" (every worker, through Redis) or "worker" (this one)
    live_workers: int
    flush_interval_seconds: float
    current: Dict[str, Any]
    peak: Dict[str, Any]
    workers: Dict[str, Dict[str, Any]]
    limits: Dict[str, Any]
    configuration: Dict[str, Any]
    recommendations: List[Dict[str, str]]
    timestamp: str


class CacheStatsResponse(BaseModel):
    cache_performance: Dict[str, Any]
    cache_health: Dict[str, Any]
    timestamp: str


class CacheInvalidateResponse(BaseModel):
    status: str  # "scheduled" (every worker, at its next flush) or "applied" (this worker)
    scope: str
    generation: int | None = None
    applies_within_seconds: float | None = None
    entries_dropped: int | None = None
    timestamp: str


class DistributedSTMStatsResponse(BaseModel):
    status: str
    distributed_stm_enabled: bool | None = None
    performance_stats: Dict[str, Any] | None = None
    processor_info: Dict[str, Any] | None = None
    expected_improvements: Dict[str, str] | None = None
    reason: str | None = None
    error: str | None = None
    timestamp: str


class MetricsResponse(BaseModel):
    timestamp: float
    scope: str | None = None  # "cluster" (every worker) or "worker" (no Redis)
    counters_since: float | None = None
    workers: Dict[str, Any] | None = None
    sessions: Dict[str, Any] | None = None
    performance: Dict[str, Any] | None = None
    resources: Dict[str, Any] | None = None
    # Redis used_memory / maxmemory / percent / maxmemory_policy (None: not sampled)
    redis_memory: Dict[str, Any] | None = None
    databases: Dict[str, Any] | None = None
    caches: Dict[str, Any] | None = None
    rates: Dict[str, Any] | None = None
    processor_manager: Dict[str, Any] | None = None
    uptime_seconds: float | None = None
    active_sessions: int | None = None
    error: str | None = None


class StatsResponse(BaseModel):
    time_range_minutes: int
    timestamp: float
    scope: str | None = None
    processor_manager: Dict[str, Any] | None = None
    current_status: Dict[str, Any] | None = None
    time_series: Dict[str, Any] | None = None
    summary: Dict[str, Any] | None = None
    error: str | None = None


class MetricStatistics(BaseModel):
    count: int
    min: float
    max: float
    avg: float


class MetricHistoryResponse(BaseModel):
    metric_name: str
    time_range_minutes: int
    timestamp: float
    statistics: MetricStatistics
    data_points: List[Dict[str, Any]]


class ConnectionPoolsResponse(BaseModel):
    status: str
    health: Dict[str, Any] | None = None
    pool_statistics: Dict[str, Any] | None = None
    error: str | None = None
    timestamp: str
