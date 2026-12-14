"""Monitoring endpoint response models."""

from typing import Any, Dict, List

from pydantic import BaseModel


class ConcurrencyResponse(BaseModel):
    status: str
    current: Dict[str, Any]
    peak: Dict[str, Any]
    limits: Dict[str, Any]
    configuration: Dict[str, Any]
    recommendations: List[Dict[str, str]]
    timestamp: str


class CacheStatsResponse(BaseModel):
    cache_performance: Dict[str, Any]
    cache_health: Dict[str, Any]
    timestamp: str


class CacheInvalidateResponse(BaseModel):
    status: str
    patterns_invalidated: int | None = None
    symbols_invalidated: int | None = None
    session_id: str | None = None
    reason: str | None = None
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
    sessions: Dict[str, Any] | None = None
    performance: Dict[str, Any] | None = None
    resources: Dict[str, Any] | None = None
    databases: Dict[str, Any] | None = None
    rates: Dict[str, Any] | None = None
    processor_manager: Dict[str, Any] | None = None
    uptime_seconds: float | None = None
    active_sessions: int | None = None
    error: str | None = None


class StatsResponse(BaseModel):
    time_range_minutes: int
    timestamp: float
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
    connection_optimization: Dict[str, Any] | None = None
    performance_improvements: Dict[str, str] | None = None
    error: str | None = None
    timestamp: str
