# Health & Status API

System health checks and status monitoring endpoints.

## Endpoints

### Health Check

Enhanced health check with metrics integration.

```http
GET /health
```

**Response** (`200 OK`):

```json
{
  "status": "healthy",
  "processor_status": "healthy",
  "service_name": "kato",
  "uptime_seconds": 3600.5,
  "issues": [],
  "metrics_collected": 1234,
  "last_collection": 1699900000.0,
  "active_sessions": 42,
  "timestamp": "2025-11-13T12:00:00Z",
  "worker_pid": 7
}
```

`worker_pid` is the uvicorn worker process that served this request. Under
multi-worker deployments (`KATO_WORKERS` > 1) consecutive calls may be answered
by different workers; the field lets clients and tests attribute per-process
state (metrics, caches, WebSocket connections) to a specific worker.

**Status Values**:
- `healthy`: All systems operational
- `degraded`: Some issues detected
- `unhealthy`: Critical issues present

**Issues**: `issues` lists what is wrong, from the answering worker's latest
samples (no store is queried, so the check stays cheap):
- `High CPU usage` (over 80%, `degraded`) and `High memory usage` (over 90%,
  `unhealthy`) of KATO's host;
- `High error rate` (over 10% of recent requests answered 5xx, `degraded`);
- `Redis memory at N% of maxmemory: ...` (90% or more, `degraded`). At 100%
  Redis refuses writes, and KATO answers them `503 STORAGE_ERROR`;
- `Redis maxmemory-policy P evicts keys when Redis is full: ...` (`degraded`).
  A full Redis under any policy but `noeviction` drops pattern frequencies,
  retirements and sessions without an error. Set `noeviction`.

Each worker samples Redis's `INFO memory` every 10 seconds, so a change shows
within 10 seconds. If KATO's Redis user may not run `INFO`, the Redis issues
are not reported and KATO logs a warning once (grant `+INFO`; see
[Helm grants](../../operations/helm-grants.md#redis)).

**Example**:

```bash
curl http://localhost:8000/health
```

**Use Cases**:
- Load balancer health checks
- Monitoring system integration
- Kubernetes liveness/readiness probes

---

### System Status

Detailed system status with session and processor statistics.

```http
GET /status
```

**Response** (`200 OK`), measured on 4 workers (the answering worker, `:7:`, holds
none of the 13 processors):

```json
{
  "status": "healthy",
  "base_processor_id": "kato",
  "uptime_seconds": 177.44228649139404,
  "sessions": {
    "total_sessions": 36,
    "active_sessions": 36,
    "expired_sessions": 0,
    "total_created": 26.0,
    "total_deleted": 26.0,
    "counters_since": 1797616321.370064,
    "scope": "cluster",
    "backend": "redis",
    "redis_url": "redis://kato_app:***@redis:6379/0"
  },
  "processors": {
    "total_processors": 13,
    "max_processors": 400,
    "eviction_ttl_seconds": 3600,
    "processors": [],
    "scope": "cluster",
    "live_workers": 4,
    "workers": {
      "70739210d8dc:10:ebaa5d50": {
        "total_processors": 0,
        "max_processors": 100
      },
      "70739210d8dc:8:217ed795": {
        "total_processors": 0,
        "max_processors": 100
      },
      "70739210d8dc:7:2665ed90": {
        "total_processors": 0,
        "max_processors": 100
      },
      "70739210d8dc:9:0de0b155": {
        "total_processors": 13,
        "max_processors": 100
      }
    },
    "processors_worker": "70739210d8dc:7:2665ed90"
  },
  "version": "<the running KATO version>"
}
```

- **`sessions`** counts the sessions held in Redis, which every worker shares: the
  same number `/health` and `/metrics` report. `total_sessions` and
  `active_sessions` are that count. `expired_sessions` is `0`, because Redis
  drops a session when its TTL runs out. `total_created` and `total_deleted`
  count what every worker created and deleted since `counters_since`, so
  sessions created before then are held but not counted as created.
- **`processors`** sums `total_processors` and `max_processors` over the live
  workers (each worker keeps its own processor cache, up to `max_processors`
  of its own), and gives each worker's counts in `workers`. The `processors`
  list is the answering worker's, named by `processors_worker`.
- **`uptime_seconds`** is the answering worker's process uptime.
- **`version`** is the running KATO's version string.
- **`scope`** is `"cluster"`, or `"worker"` without Redis: then every number
  is the answering worker's own, and `sessions` counts the sessions in its
  memory (`backend` `"memory"`).

**Example**:

```bash
curl http://localhost:8000/status
```

**Note**: `processors` reports the processor cache only — it does not include a
learned-pattern count. For that, use
[`GET /patterns/count`](utility.md#get-pattern-count).

---

## Kubernetes Integration

### Liveness Probe

```yaml
livenessProbe:
  httpGet:
    path: /health
    port: 8000
  initialDelaySeconds: 30
  periodSeconds: 10
```

### Readiness Probe

```yaml
readinessProbe:
  httpGet:
    path: /health
    port: 8000
  initialDelaySeconds: 5
  periodSeconds: 5
```

---

## Monitoring Integration

### Prometheus

```python
import requests

response = requests.get("http://localhost:8000/health")
health = response.json()

# Expose as Prometheus metrics
kato_up = 1 if health["status"] == "healthy" else 0
kato_uptime_seconds = health["uptime_seconds"]
kato_active_sessions = health["active_sessions"]
```

### Datadog

```python
from datadog import statsd

response = requests.get("http://localhost:8000/health")
health = response.json()

statsd.gauge('kato.uptime', health["uptime_seconds"])
statsd.gauge('kato.active_sessions', health["active_sessions"])
statsd.gauge('kato.metrics_collected', health["metrics_collected"])
```

---

## See Also

- [Monitoring API](monitoring.md) - Detailed metrics and performance data
- [Configuration Guide](../../operations/configuration.md)
- [Monitoring Guide](../../operations/monitoring.md)
