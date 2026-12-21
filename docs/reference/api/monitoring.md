# Monitoring & Metrics API

Performance monitoring, metrics collection, and operational insights.

## How the numbers are collected

Every worker process records its requests, store calls and cache events
without locks or I/O, and every few seconds
(`KATO_MONITOR_FLUSH_SECONDS`, default 5) adds what changed to shared totals
in Redis. Each flush is applied exactly once, so a retried flush never counts
twice. The routes below read those totals, so **every worker answers with the
same numbers**: `scope` is `"cluster"`. Without Redis (no `REDIS_URL`) a
worker answers with its own numbers and `scope` is `"worker"`.

- **Errors** are server errors (status 500 and above). Client errors (4xx) are
  counted separately as `client_errors`.
- **Times** are in seconds. Latency percentiles (p50, p95, p99) come from
  fixed histogram buckets between 1 ms and 30 s.
- **Store calls** are counted per store (`clickhouse`, `qdrant`, `redis`) and
  per client (`data`, `purge`, `sessions`, `streams`, `events`, `vectors`). A
  Qdrant "not found" (a node's first search, before its collection exists) is
  an answer, not an error.
- **Counting starts** at `counters_since`. It restarts only if the monitor's
  Redis keys are lost.

See [Monitoring](../../operations/monitoring.md) for the Redis keys, their
memory use and the failure modes.

## Endpoints

### Concurrency Metrics

Requests in flight and their peak, summed over every worker and given per
worker.

```http
GET /concurrency
```

**Response** (`200 OK`), measured on 4 workers with `KATO_LIMIT_CONCURRENCY=10` and
`KATO_MONITOR_FLUSH_SECONDS=1`, while one worker held 8 requests and another 2:

```json
{
  "status": "warning",
  "scope": "cluster",
  "live_workers": 4,
  "flush_interval_seconds": 1.0,
  "current": {
    "concurrent_requests": 10,
    "utilization_percent": 25,
    "busiest_worker": {
      "concurrent_requests": 8,
      "utilization_percent": 80
    }
  },
  "peak": {
    "concurrent_requests": 8,
    "utilization_percent": 80
  },
  "workers": {
    "5104b25d2468:7:c9580b20": {"concurrent_requests": 8, "peak_concurrent_requests": 8, "utilization_percent": 80},
    "5104b25d2468:8:b1417c72": {"concurrent_requests": 2, "peak_concurrent_requests": 3, "utilization_percent": 20},
    "5104b25d2468:9:cc5abad3": {"concurrent_requests": 0, "peak_concurrent_requests": 1, "utilization_percent": 0},
    "5104b25d2468:10:63543ace": {"concurrent_requests": 0, "peak_concurrent_requests": 1, "utilization_percent": 0}
  },
  "limits": {
    "per_worker": 10,
    "warning_threshold": 8,
    "critical_threshold": 9,
    "total_capacity": 40
  },
  "configuration": {
    "workers": 4,
    "backlog": 2048,
    "max_requests": "unlimited"
  },
  "recommendations": [
    {
      "level": "warning",
      "message": "Peak concurrent requests on one worker (8) exceeded 80% of the per-worker limit (10). Consider increasing --workers or --limit-concurrency for headroom."
    }
  ],
  "timestamp": "2026-12-18T18:00:07.081220+00:00"
}
```

| Field | Meaning |
|-------|---------|
| `current.concurrent_requests` | Requests in flight on every live worker |
| `current.utilization_percent` | That total against the live workers' capacity (`per_worker × live_workers`) |
| `current.busiest_worker` | The worker with the most requests in flight, against its own limit |
| `peak` | The highest number any live worker had in flight since it started |
| `workers` | Each live worker's requests in flight, its peak, and its utilization, by worker id (`<hostname>:<pid>:<random>`) |
| `limits.total_capacity` | `KATO_LIMIT_CONCURRENCY × KATO_WORKERS` |

Each worker reports its numbers at every monitor flush
(`KATO_MONITOR_FLUSH_SECONDS`), so they are at most one flush interval old. A
worker that stops reporting leaves `workers` after three flush intervals.

**Status levels** follow the busiest worker, because uvicorn applies
`--limit-concurrency` to each worker on its own: a worker at its limit answers
`503` while the others still have room.
- `healthy`: the busiest worker is below `warning_threshold` (80% of its limit)
- `warning`: it is at `warning_threshold` or above
- `critical`: it is at `critical_threshold` (95% of its limit) or above

---

### Cache Statistics

The in-process caches and the monitor's own health.

```http
GET /cache/stats
```

**Response** (`200 OK`):

```json
{
  "cache_performance": {
    "scope": "cluster",
    "counters_since": 1797278385.68,
    "caches": {
      "symbol_table": {"hit": 950, "reload_cold": 12, "reload_invalidated": 30,
                       "reload_version": 8, "invalidate": 41, "hit_rate": 0.95, "entries": 5200},
      "session_searcher": {"hit": 4100, "miss": 60, "evict": 0, "hit_rate": 0.986, "entries": 48},
      "processor": {"hit": 5200, "create": 12, "evict": 0, "expire": 3, "hit_rate": 0.998, "entries": 9},
      "vector_staging": {"staged": 300, "hit": 290, "miss": 0, "discarded": 290},
      "session_count": {"hit": 410, "miss": 80, "hit_rate": 0.837},
      "metrics_response": {"hit": 900, "miss": 220, "hit_rate": 0.804},
      "invalidation": {"applied": 4, "entries_dropped": 61}
    }
  },
  "cache_health": {
    "status": "healthy",
    "scope": "cluster",
    "live_workers": 4,
    "flush_interval_seconds": 5.0,
    "cache_generation": 1,
    "dropped_events": 0,
    "flush_failures": 0,
    "workers": {
      "kato-7d9f:9:1a7f9636": {"cache_generation": 1, "queued_events": 0,
                                "dropped_events": 0, "flush_failures": 0}
    }
  },
  "timestamp": "2026-12-14T20:00:06Z"
}
```

- **Caches.** Event counts are totals since `counters_since`. `entries` is the
  number held now, summed over live workers. A reload or a create counts as a
  miss in `hit_rate`.
- **Symbol table reload reasons:**
  - `reload_cold`: the first use;
  - `reload_invalidated`: this worker learned or cleared;
  - `reload_version`: another worker changed the node's statistics.
- **`cache_health.status`:**
  - `healthy`;
  - `degraded`: events were dropped, or the workers disagree on the cache
    generation for longer than a flush;
  - `local_only`: there is no Redis.

This route reads a fixed set of Redis keys and never SCANs the keyspace.

---

### Invalidate Cache

Clear every worker's symbol tables and session searchers.

```http
POST /cache/invalidate
```

**Response** (`200 OK`):

```json
{
  "status": "scheduled",
  "scope": "cluster",
  "generation": 2,
  "applies_within_seconds": 6.0,
  "entries_dropped": null,
  "timestamp": "2026-12-14T20:04:15Z"
}
```

- **How it reaches every worker.** The request raises the cluster's cache
  generation. Each worker applies it at its next flush, within
  `applies_within_seconds`.
- **Checking it.** `/cache/stats` shows each worker's `cache_generation`. The
  caches refill on use.
- **Without Redis,** `status` is `"applied"` and `scope` is `"worker"`, and
  `entries_dropped` counts this worker's entries.

Answers `503` when Redis cannot be reached.

---

### Distributed STM Statistics

Get distributed STM performance statistics.

```http
GET /distributed-stm/stats
```

**Response** (`200 OK`):

```json
{
  "status": "active",
  "distributed_stm_enabled": true,
  "performance_stats": {
    "streams": [
      {
        "processor_id": "user_alice_kato",
        "node_id": "user_alice",
        "stream_key": "stm:events:user_alice_kato",
        "stream_length": 412,
        "maxlen": 1000,
        "events_published": 37,
        "publish_failures": 0,
        "events_consumed": 0,
        "sync_operations": 0
      }
    ],
    "global_stream": {"stream_key": "stm:global", "length": 1000, "maxlen": 1000},
    "config": {"maxlen": 1000, "global_maxlen": 1000},
    "worker_pid": 8
  },
  "processor_info": {
    "total_active_processors": 1,
    "processors_with_streams": 1
  },
  "timestamp": "2025-11-13T12:00:00Z"
}
```

`streams` lists the nodes this worker process has served. The counters
(`events_published`, `publish_failures`, ...) count this worker's activity;
`stream_length` and the global length are read from Redis, so every worker
reports the same values. `status` is `idle` before the worker has served a
node, and `disabled` when `KATO_DISTRIBUTED_STM_ENABLED=false`.

---

### Comprehensive Metrics

Requests, errors, latency, store calls, caches, resources and processors.

```http
GET /metrics
```

**Response** (`200 OK`, abridged):

```json
{
  "timestamp": 1797278400.0,
  "scope": "cluster",
  "counters_since": 1797278385.68,
  "workers": {"live": 4, "ids": ["kato-7d9f:9:1a7f9636", "..."]},
  "sessions": {
    "total_created": 1234,
    "total_deleted": 1192,
    "active": 42,
    "operations_total": 98000
  },
  "performance": {
    "total_requests": 100000,
    "total_errors": 5,
    "client_errors": 140,
    "error_rate": 0.0004,
    "error_rate_total": 0.00005,
    "error_rate_window_seconds": 300,
    "average_response_time": 0.021,
    "avg_seconds": 0.021, "p50_seconds": 0.012, "p95_seconds": 0.045, "p99_seconds": 0.19,
    "by_operation": {
      "observe": {"count": 60000, "errors": 0, "client_errors": 12, "avg_seconds": 0.018,
                  "p50_seconds": 0.017, "p95_seconds": 0.025, "p99_seconds": 0.17},
      "learn": {"count": 900, "errors": 1, "client_errors": 0, "avg_seconds": 0.08,
                "p50_seconds": 0.075, "p95_seconds": 0.098, "p99_seconds": 0.2}
    }
  },
  "resources": {"cpu_percent": 45.2, "memory_percent": 62.8, "disk_percent": 35.1},
  "redis_memory": {"used_bytes": 1843200000, "max_bytes": 8589934592, "percent": 21.5,
                   "policy": "noeviction"},
  "databases": {
    "clickhouse": {"operations": 5000, "errors": 0, "avg_response_time": 0.0038,
                   "p50_seconds": 0.003, "p95_seconds": 0.009, "p99_seconds": 0.04,
                   "by_client": {"data": {"operations": 5000, "errors": 0, "avg_response_time": 0.0038}}},
    "qdrant": {"operations": 3000, "errors": 0, "avg_response_time": 0.0031},
    "redis": {"operations": 80000, "errors": 0, "avg_response_time": 0.0005,
              "by_client": {"sessions": {"operations": 60000, "errors": 0, "avg_response_time": 0.0004}}}
  },
  "caches": {"symbol_table": {"hit": 950, "hit_rate": 0.95, "entries": 5200}},
  "rates": {
    "requests_per_second": 12.5, "requests_per_minute": 750, "errors_per_minute": 0,
    "sessions_per_minute": 2, "clickhouse_ops_per_second": 4.1,
    "qdrant_ops_per_second": 1.2, "redis_ops_per_second": 60.3
  },
  "processor_manager": {
    "total_processors": 9,
    "max_processors": 400,
    "eviction_ttl_seconds": 3600,
    "processors": [],
    "scope": "cluster"
  },
  "uptime_seconds": 3600.5,
  "active_sessions": 42
}
```

- **Error rates.**
  - `performance.error_rate` is the share of requests in the last
    `error_rate_window_seconds` (300) that were server errors, as a fraction,
    so an alert on it reacts to the present.
  - `error_rate_total` covers everything since `counters_since`.
  - Without Redis both cover this worker's whole run.
- **Rates** cover the last minute.
- **Redis memory.** `redis_memory` is Redis's `used_memory`, `maxmemory`
  (`max_bytes`, 0 for no limit), their ratio as `percent` (null without a
  limit) and `maxmemory_policy` (`policy`), from the workers' latest `INFO
  memory` samples, taken every 10 seconds. It is null when no worker could
  sample it (no Redis, or a Redis user without `+INFO`). `/health` reports
  Redis at 90% or more of its limit, and any policy but `noeviction`.
  Prometheus (`/metrics-prom`) exports `kato_redis_memory_used_bytes` and
  `kato_redis_memory_max_bytes`.
- **Processors.** `processor_manager.total_processors` and `max_processors`
  are summed over live workers. Each worker holds at most
  `KATO_MAX_PROCESSORS`, so `max_processors` is that limit times the live
  workers. `processors` lists only the answering worker's processors.
- **Operation names** come from the route:
  - session routes have short names: `observe`, `observe_sequence`, `learn`,
    `predictions`, `stm`, `clear_stm`, `clear_all`, `get_config`,
    `update_config`, `create_session`, `get_session`, `delete_session`,
    `extend_session`, `finalize_training`, `percept_data`, `cognition_data`,
    `session_exists`, `sessions_count`;
  - every other route is named `<method>_<path>`, e.g. `get_metrics`;
  - a request no route matched is `unmatched`.

The response is cached per worker for `METRICS_CACHE_TTL_SECONDS` (default 5).

---

### Time-Series Statistics

Time series of the last N minutes, plus a summary.

```http
GET /stats?minutes=10
```

**Parameters**:
| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `minutes` | integer (query) | 10 | Time window, 1 to 1440 |

**Response** (`200 OK`):

```json
{
  "time_range_minutes": 10,
  "timestamp": 1797278400.0,
  "scope": "cluster",
  "processor_manager": {...},
  "current_status": {
    "status": "healthy",
    "issues": [],
    "metrics": {"cpu_percent": 45.2, "memory_percent": 62.8, "error_rate": 0.0,
                "redis_memory_percent": 21.5},
    "timestamp": "2026-12-14T20:00:00Z"
  },
  "time_series": {
    "kato_cpu_usage_percent": [
      {"timestamp": 1797277800.0, "value": 45.2},
      {"timestamp": 1797277810.0, "value": 47.1}
    ],
    "kato_requests_total": [...],
    "clickhouse_operations": [...]
  },
  "summary": {"sessions": {...}, "performance": {...}, "resources": {...}, "databases": {...}}
}
```

- **Point spacing.** Points are 10 seconds apart up to 60 minutes and 5
  minutes apart beyond, oldest first, with `timestamp` in epoch seconds. A
  bucket with no activity has no point.
- **Resource series** (CPU, memory, disk) hold one sample per bucket.
- **Count series** hold that bucket's count, for example requests in those
  10 seconds.
- **`*_response_time` and `kato_request_duration_seconds`** are averages, in
  seconds.

**Series**:
- **Resources (0-100):** `kato_cpu_usage_percent`,
  `kato_memory_usage_percent`, `kato_disk_usage_percent`
- **Requests:** `kato_requests_total`, `kato_errors_total` (server errors),
  `kato_request_duration_seconds`
- **Sessions:** `sessions_created`, `sessions_deleted`
- **Stores:** `clickhouse_operations`, `clickhouse_errors`,
  `clickhouse_response_time`, and the same three for `qdrant` and `redis`

---

### Specific Metric History

One of the series above, with its statistics.

```http
GET /metrics/{metric_name}?minutes=10
```

**Example**:

```bash
curl "http://localhost:8000/metrics/kato_cpu_usage_percent?minutes=30"
```

**Response** (`200 OK`):

```json
{
  "metric_name": "kato_cpu_usage_percent",
  "time_range_minutes": 30,
  "timestamp": 1797278400.0,
  "statistics": {"count": 180, "min": 35.2, "max": 78.5, "avg": 52.3},
  "data_points": [
    {"timestamp": 1797276600.0, "value": 45.2},
    {"timestamp": 1797276610.0, "value": 47.1}
  ]
}
```

An unknown name, or a window with no points, answers `404`.

---

### Connection Pool Status

Connection health, pool use and calls in flight.

```http
GET /connection-pools
```

**Response** (`200 OK`):

```json
{
  "status": "healthy",
  "health": {
    "redis": {"healthy": true, "last_check": 1797278390.1, "error_count": 0,
              "last_error": null, "response_time_ms": 0.8},
    "clickhouse": {"healthy": true, "...": "..."},
    "qdrant": {"healthy": true, "...": "..."}
  },
  "pool_statistics": {
    "scope": "cluster",
    "live_workers": 4,
    "total": {
      "pools": {
        "redis": {"sessions": {"in_use": 1, "idle": 3, "open": 4, "max": 200},
                  "data": {"in_use": 0, "idle": 4, "open": 4, "max": 800}},
        "clickhouse": {"http": {"pools": 4, "opened": 4, "idle_slots": 32, "max": 32}}
      },
      "inflight": {"clickhouse": 1, "redis": 0, "qdrant": 0}
    },
    "workers": {"kato-7d9f:9:1a7f9636": {"pools": {...}, "inflight": {...}}}
  },
  "timestamp": "2026-12-14T20:00:00Z"
}
```

- **`health`** is the answering worker's own connection checks.
- **`pool_statistics`** is summed over live workers, with each worker's own
  numbers under `workers`.
- **`inflight`** counts store calls running at the last flush, so a stalled
  store shows here while its calls wait.

---

### Prometheus

```http
GET /metrics-prom
```

This pod's numbers in Prometheus text format: one pod is one scrape target,
so a sum over pods counts everything once.

Counters:
- `kato_requests_total{op,status}`
- `kato_store_calls_total{store,client,op}`
- `kato_store_errors_total{store,client,op}`
- `kato_cache_events_total{cache,event}`
- `kato_sessions_total{event}`

Histograms:
- `kato_request_duration_seconds{op}`
- `kato_store_duration_seconds{store,client}`

Gauges:
- `kato_store_inflight{store}`
- `kato_processors{kind}`
- `kato_cache_entries{cache}`
- `kato_workers`
- `kato_monitor_dropped_events_total`

```promql
# Server-error share of requests over 5 minutes
sum(rate(kato_requests_total{status=~"5.."}[5m])) / sum(rate(kato_requests_total[5m]))

# p95 observe latency
histogram_quantile(0.95, sum by (le) (rate(kato_request_duration_seconds_bucket{op="observe"}[5m])))

# ClickHouse calls in flight
sum(kato_store_inflight{store="clickhouse"})
```

---

## Monitoring Best Practices

### 1. Set Up Alerts

```python
# Example: Alert on high concurrency
response = requests.get("http://localhost:8000/concurrency")
metrics = response.json()

if metrics["current"]["utilization_percent"] > 80:
    send_alert("KATO concurrency > 80%")
```

### 2. Track Cache Performance

```python
response = requests.get("http://localhost:8000/cache/stats")
caches = response.json()["cache_performance"]["caches"]

# Alert when predictions keep rebuilding the symbol table
if caches.get("symbol_table", {}).get("hit_rate", 1.0) < 0.5:
    send_alert(f"Symbol table hit rate low: {caches['symbol_table']['hit_rate']}")
```

### 3. Monitor Resource Usage

```python
response = requests.get("http://localhost:8000/metrics")
resources = response.json()["resources"]

if resources["memory_percent"] > 90:
    send_alert("High memory usage")
```

### 4. Track Error Rates

```python
response = requests.get("http://localhost:8000/metrics")
perf = response.json()["performance"]

if perf["error_rate"] > 0.01:  # over 1% of the last 5 minutes' requests failed
    send_alert(f"Error rate: {perf['error_rate']}")
```

---

## See Also

- [Health API](health.md) - Basic health checks
- [Monitoring Guide](../../operations/monitoring.md) - Complete monitoring setup
- [Performance Tuning](../../operations/performance-tuning.md)
