"""Monitoring responses built from the aggregated numbers.

The fields kato-dashboard reads keep their names and units:
- /metrics: sessions.{active,total_created}, performance.{total_requests,
  error_rate (a fraction)}, processor_manager.{total_processors,
  max_processors,eviction_ttl_seconds}, resources.{cpu_percent,
  memory_percent} (0-100);
- /stats: time_series.<name> as [{timestamp (epoch s), value}], oldest first.

Errors are server errors (status >= 500); client errors (4xx) are counted
separately. performance.error_rate is the server-error share of the last
ERROR_RATE_WINDOW seconds, so an alert on it reacts to what is happening now;
error_rate_total covers everything since counters_since.
"""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Any

from kato.monitoring import redis_memory
from kato.monitoring.recorder import BUCKETS, N_BUCKETS, histogram_quantile

ERROR_RATE_WINDOW = 300
STORES = ('clickhouse', 'qdrant', 'redis')

RESOURCE_SERIES = ('kato_cpu_usage_percent', 'kato_memory_usage_percent', 'kato_disk_usage_percent')

# Series /stats and /metrics/{name} serve. Resource series are samples (one
# per bucket); the others are per-bucket counts, or averages for *_time.
SERIES = (
    'kato_cpu_usage_percent', 'kato_memory_usage_percent', 'kato_disk_usage_percent',
    'kato_requests_total', 'kato_errors_total', 'kato_request_duration_seconds',
    'sessions_created', 'sessions_deleted',
    'clickhouse_operations', 'clickhouse_errors', 'clickhouse_response_time',
    'qdrant_operations', 'qdrant_errors', 'qdrant_response_time',
    'redis_operations', 'redis_errors', 'redis_response_time',
)


def parse(fields: dict[str, float]) -> dict[str, Any]:
    """Aggregator hash fields -> counters, histograms, gauges, samples."""
    counters: dict[tuple[str, tuple[str, ...]], float] = {}
    hist: dict[tuple[str, tuple[str, ...]], list[float]] = {}
    gauges: dict[tuple[str, tuple[str, ...]], float] = {}
    samples: dict[str, float] = {}
    for field, value in fields.items():
        parts = field.split('|')
        kind = parts[0]
        if kind == 'r':
            samples[parts[1]] = value
            continue
        if len(parts) < 3:
            continue
        name = parts[1]
        labels = tuple(parts[2].split(',')) if parts[2] else ()
        key = (name, labels)
        if kind == 'c':
            counters[key] = value
        elif kind == 'g':
            gauges[key] = value
        elif kind in ('h', 'hs', 'hn'):
            h = hist.setdefault(key, [0.0] * N_BUCKETS + [0.0, 0.0])
            if kind == 'h' and len(parts) == 4:
                h[int(parts[3])] = value
            elif kind == 'hs':
                h[N_BUCKETS] = value
            elif kind == 'hn':
                h[N_BUCKETS + 1] = value
    return {'counters': counters, 'hist': hist, 'gauges': gauges, 'samples': samples}


def _sum(counters: dict, name: str, match=lambda labels: True) -> float:
    return sum(v for (n, labels), v in counters.items() if n == name and match(labels))


def _hist_sum(hist: dict, name: str, match=lambda labels: True) -> list[float]:
    out = [0.0] * (N_BUCKETS + 2)
    for (n, labels), h in hist.items():
        if n == name and match(labels):
            out = [a + b for a, b in zip(out, h, strict=True)]
    return out


def _avg(h: list[float]) -> float:
    return h[N_BUCKETS] / h[N_BUCKETS + 1] if h[N_BUCKETS + 1] else 0.0


def _latency(h: list[float]) -> dict[str, float]:
    return {
        'avg_seconds': _avg(h),
        'p50_seconds': histogram_quantile(0.50, h) or 0.0,
        'p95_seconds': histogram_quantile(0.95, h) or 0.0,
        'p99_seconds': histogram_quantile(0.99, h) or 0.0,
    }


def _server_error(labels: tuple[str, ...]) -> bool:
    return len(labels) > 1 and labels[1][:1] == '5'


def _client_error(labels: tuple[str, ...]) -> bool:
    return len(labels) > 1 and labels[1][:1] == '4'


def _worker_gauges(view: dict) -> dict[str, dict[tuple[str, tuple[str, ...]], float]]:
    return {w: parse(g)['gauges'] for w, g in view.get('workers', {}).items()}


def _gauge_total(per_worker: dict, name: str, labels: tuple[str, ...] = ()) -> float:
    return sum(g.get((name, labels), 0.0) for g in per_worker.values())


def _resources(per_worker: dict, local: dict[str, float]) -> dict[str, float]:
    values: dict[str, list[float]] = defaultdict(list)
    for gauges in per_worker.values():
        for (name, labels), value in gauges.items():
            if name == 'resource' and labels:
                values[labels[0]].append(value)
    pick = {k: max(v) for k, v in values.items()} or dict(local)
    return {
        'cpu_percent': float(pick.get('kato_cpu_usage_percent', 0.0)),
        'memory_percent': float(pick.get('kato_memory_usage_percent', 0.0)),
        'disk_percent': float(pick.get('kato_disk_usage_percent', 0.0)),
    }


def _redis_memory(per_worker: dict, local: dict[str, Any] | None) -> dict[str, Any] | None:
    """Redis's memory as the workers last sampled it (they share one Redis, so
    the largest reading is the latest), with this worker's policy reading."""
    used = [g[('redis_memory', ('used_bytes',))] for g in per_worker.values()
            if ('redis_memory', ('used_bytes',)) in g]
    maximum = [g[('redis_memory', ('max_bytes',))] for g in per_worker.values()
               if ('redis_memory', ('max_bytes',)) in g]
    if not used and not local:
        return None
    sample = dict(local or {})
    if used:
        sample['used_bytes'] = int(max(used))
        sample['max_bytes'] = int(max(maximum)) if maximum else int(sample.get('max_bytes', 0))
        sample['percent'] = (100.0 * sample['used_bytes'] / sample['max_bytes']) if sample['max_bytes'] else None
    sample.setdefault('policy', None)
    return sample


def _window(series: list[tuple[float, dict]], seconds: float) -> dict[str, Any]:
    cutoff = time.time() - seconds
    merged: dict[str, float] = defaultdict(float)
    for ts, fields in series:
        if ts >= cutoff:
            for field, value in fields.items():
                if not field.startswith('r|'):
                    merged[field] += value
    return parse(dict(merged))


def _store_section(counters: dict, hist: dict, store: str) -> dict[str, Any]:
    is_store = lambda labels: labels[:1] == (store,)  # noqa: E731
    h = _hist_sum(hist, 'store_seconds', is_store)
    section: dict[str, Any] = {
        'operations': _sum(counters, 'store_calls', is_store),
        'errors': _sum(counters, 'store_errors', is_store),
        'avg_response_time': _avg(h),
        **_latency(h),
    }
    clients = sorted({labels[1] for (n, labels) in counters
                      if n == 'store_calls' and labels[:1] == (store,) and len(labels) > 1})
    if clients:
        section['by_client'] = {}
        for client in clients:
            same = lambda labels, c=client: labels[:2] == (store, c)  # noqa: E731
            hc = _hist_sum(hist, 'store_seconds', same)
            section['by_client'][client] = {
                'operations': _sum(counters, 'store_calls', same),
                'errors': _sum(counters, 'store_errors', same),
                'avg_response_time': _avg(hc),
            }
    return section


def caches_section(counters: dict, per_worker: dict) -> dict[str, Any]:
    events: dict[str, dict[str, float]] = defaultdict(dict)
    for (name, labels), value in counters.items():
        if name == 'cache' and len(labels) == 2:
            events[labels[0]][labels[1]] = value
    out: dict[str, Any] = {}
    for cache, ev in sorted(events.items()):
        # A reload (symbol table) or a create (processor) is a miss too.
        hits = ev.get('hit', 0.0)
        misses = sum(v for k, v in ev.items() if k in ('miss', 'create') or k.startswith('reload_'))
        entry: dict[str, Any] = dict(sorted(ev.items()))
        if hits or misses:
            entry['hit_rate'] = hits / (hits + misses)
        out[cache] = entry
    for (name, labels) in {k for g in per_worker.values() for k in g}:
        if name == 'cache_entries' and labels:
            out.setdefault(labels[0], {})['entries'] = _gauge_total(per_worker, name, labels)
    return out


def metrics_report(view: dict, series: list | None, local_resources: dict,
                   processor_stats: dict, active_sessions: int, startup_time: float,
                   now: float | None = None,
                   local_redis_memory: dict[str, Any] | None = None) -> dict[str, Any]:
    now = now or time.time()
    p = parse(view['totals'])
    counters, hist = p['counters'], p['hist']
    per_worker = _worker_gauges(view)

    total_requests = _sum(counters, 'requests')
    server_errors = _sum(counters, 'requests', _server_error)
    client_errors = _sum(counters, 'requests', _client_error)
    request_h = _hist_sum(hist, 'request_seconds')

    recent = _window(series or [], ERROR_RATE_WINDOW)
    recent_requests = _sum(recent['counters'], 'requests')
    recent_errors = _sum(recent['counters'], 'requests', _server_error)
    last_minute = _window(series or [], 60)
    lm = last_minute['counters']

    by_operation: dict[str, dict[str, Any]] = {}
    for op in sorted({labels[0] for (n, labels) in counters if n == 'requests' and labels}):
        same = lambda labels, o=op: labels[:1] == (o,)  # noqa: E731
        h = _hist_sum(hist, 'request_seconds', same)
        by_operation[op] = {
            'count': _sum(counters, 'requests', same),
            'errors': _sum(counters, 'requests', lambda labels, o=op: labels[:1] == (o,) and _server_error(labels)),
            'client_errors': _sum(counters, 'requests', lambda labels, o=op: labels[:1] == (o,) and _client_error(labels)),
            **_latency(h),
        }

    processors = dict(processor_stats or {})
    if per_worker:
        processors['total_processors'] = int(_gauge_total(per_worker, 'processors', ('count',)))
        processors['max_processors'] = int(_gauge_total(per_worker, 'processors', ('max',)))
    processors['scope'] = view['scope']

    rates = {
        'requests_per_second': _sum(lm, 'requests') / 60.0,
        'requests_per_minute': _sum(lm, 'requests'),
        'errors_per_minute': _sum(lm, 'requests', _server_error),
        'sessions_per_minute': lm.get(('sessions', ('created',)), 0.0),
    }
    for store in STORES:
        rates[f'{store}_ops_per_second'] = _sum(lm, 'store_calls', lambda labels, s=store: labels[:1] == (s,)) / 60.0

    return {
        'timestamp': now,
        'scope': view['scope'],
        'counters_since': view.get('since'),
        'workers': {'live': len(view.get('workers', {})), 'ids': sorted(view.get('workers', {}))},
        'sessions': {
            'total_created': counters.get(('sessions', ('created',)), 0.0),
            'total_deleted': counters.get(('sessions', ('deleted',)), 0.0),
            'active': active_sessions,
            'operations_total': _sum(counters, 'requests', lambda labels: labels[:1] != ('unmatched',)),
        },
        'performance': {
            'total_requests': total_requests,
            'total_errors': server_errors,
            'client_errors': client_errors,
            # No time buckets (no Redis): the whole run is the only window.
            'error_rate': ((recent_errors / recent_requests) if recent_requests else 0.0)
                          if series is not None else
                          ((server_errors / total_requests) if total_requests else 0.0),
            'error_rate_total': (server_errors / total_requests) if total_requests else 0.0,
            'error_rate_window_seconds': ERROR_RATE_WINDOW,
            'average_response_time': _avg(request_h),
            **_latency(request_h),
            'by_operation': by_operation,
        },
        'resources': _resources(per_worker, local_resources),
        'redis_memory': _redis_memory(per_worker, local_redis_memory),
        'databases': {store: _store_section(counters, hist, store) for store in STORES},
        'caches': caches_section(counters, per_worker),
        'rates': rates,
        'processor_manager': processors,
        'uptime_seconds': now - startup_time,
        'active_sessions': active_sessions,
    }


def series_report(series: list[tuple[float, dict]], names: tuple[str, ...] = SERIES) -> dict[str, list[dict]]:
    """[{timestamp, value}] per series name, oldest first; empty buckets skipped."""
    out: dict[str, list[dict]] = {name: [] for name in names}
    for ts, fields in series:
        samples = {k[2:]: v for k, v in fields.items() if k.startswith('r|')}
        p = parse({k: v for k, v in fields.items() if not k.startswith('r|')})
        c, h = p['counters'], p['hist']
        values: dict[str, float] = {
            'kato_requests_total': _sum(c, 'requests'),
            'kato_errors_total': _sum(c, 'requests', _server_error),
            'kato_request_duration_seconds': _avg(_hist_sum(h, 'request_seconds')),
            'sessions_created': c.get(('sessions', ('created',)), 0.0),
            'sessions_deleted': c.get(('sessions', ('deleted',)), 0.0),
        }
        for store in STORES:
            is_store = lambda labels, s=store: labels[:1] == (s,)  # noqa: E731
            values[f'{store}_operations'] = _sum(c, 'store_calls', is_store)
            values[f'{store}_errors'] = _sum(c, 'store_errors', is_store)
            values[f'{store}_response_time'] = _avg(_hist_sum(h, 'store_seconds', is_store))
        active = any(not f.startswith('r|') for f in fields)
        for name in names:
            if name in RESOURCE_SERIES:
                if name in samples:
                    out[name].append({'timestamp': ts, 'value': samples[name]})
            elif active and name in values:
                out[name].append({'timestamp': ts, 'value': values[name]})
    return out


def health_from(resources: dict[str, float], recent_error_rate: float,
                redis: dict[str, Any] | None = None) -> dict[str, Any]:
    """Status and issues from resources, the recent error rate and, when
    sampled, Redis's memory (see redis_memory)."""
    issues = []
    status = 'healthy'
    cpu = resources.get('cpu_percent')
    memory = resources.get('memory_percent')
    if cpu is not None and cpu > 80:
        issues.append('High CPU usage')
        status = 'degraded'
    if recent_error_rate > 0.1:
        issues.append('High error rate')
        status = 'degraded'
    if memory is not None and memory > 90:
        issues.append('High memory usage')
        status = 'unhealthy'
    redis_issues = redis_memory.issues(redis)
    if redis_issues:
        issues.extend(redis_issues)
        if status == 'healthy':
            status = 'degraded'
    return {'status': status, 'issues': issues,
            'metrics': {'cpu_percent': cpu, 'memory_percent': memory, 'error_rate': recent_error_rate,
                        'redis_memory_percent': redis.get('percent') if redis else None}}


def prometheus_text(view: dict, local_gauges: dict[str, float] | None = None) -> str:
    """Prometheus exposition of one pod's numbers (counters, histograms, gauges)."""
    p = parse(view['totals'])
    counters, hist = p['counters'], p['hist']
    lines: list[str] = []

    def esc(v: str) -> str:
        return v.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')

    def lbl(pairs: list[tuple[str, str]]) -> str:
        return '{' + ','.join(f'{k}="{esc(v)}"' for k, v in pairs) + '}' if pairs else ''

    def counter_family(prom: str, name: str, keys: tuple[str, ...], help_: str) -> None:
        rows = sorted((labels, v) for (n, labels), v in counters.items() if n == name)
        lines.append(f'# HELP {prom} {help_}')
        lines.append(f'# TYPE {prom} counter')
        for labels, v in rows:
            lines.append(f'{prom}{lbl(list(zip(keys, labels, strict=False)))} {v:g}')

    def hist_family(prom: str, name: str, keys: tuple[str, ...], help_: str) -> None:
        lines.append(f'# HELP {prom} {help_}')
        lines.append(f'# TYPE {prom} histogram')
        for (n, labels), h in sorted(hist.items()):
            if n != name:
                continue
            base = list(zip(keys, labels, strict=False))
            cumulative = 0.0
            for i in range(N_BUCKETS):
                cumulative += h[i]
                le = f'{BUCKETS[i]:g}' if i < len(BUCKETS) else '+Inf'
                lines.append(f'{prom}_bucket{lbl(base + [("le", le)])} {cumulative:g}')
            lines.append(f'{prom}_sum{lbl(base)} {h[N_BUCKETS]:.6f}')
            lines.append(f'{prom}_count{lbl(base)} {h[N_BUCKETS + 1]:g}')

    counter_family('kato_requests_total', 'requests', ('op', 'status'), 'HTTP requests by operation and status')
    hist_family('kato_request_duration_seconds', 'request_seconds', ('op',), 'HTTP request duration')
    counter_family('kato_store_calls_total', 'store_calls', ('store', 'client', 'op'), 'Calls to ClickHouse, Qdrant and Redis')
    counter_family('kato_store_errors_total', 'store_errors', ('store', 'client', 'op'), 'Store calls that raised')
    hist_family('kato_store_duration_seconds', 'store_seconds', ('store', 'client'), 'Store call duration')
    counter_family('kato_cache_events_total', 'cache', ('cache', 'event'), 'Cache hits, misses, reloads and evictions')
    counter_family('kato_sessions_total', 'sessions', ('event',), 'Sessions created and deleted')

    per_worker = _worker_gauges(view)
    gauge_rows: dict[tuple[str, tuple[str, ...]], float] = defaultdict(float)
    for gauges in per_worker.values():
        for key, value in gauges.items():
            gauge_rows[key] += value
    prom_gauges = (
        ('kato_store_inflight', 'store_inflight', ('store',), 'Store calls in flight'),
        ('kato_processors', 'processors', ('kind',), 'Cached processors (count) and their limit (max)'),
        ('kato_cache_entries', 'cache_entries', ('cache',), 'Entries held by in-process caches'),
        ('kato_monitor_dropped_events_total', 'monitor', None, 'Monitor events dropped (queue full)'),
    )
    for prom, name, keys, help_ in prom_gauges:
        lines.append(f'# HELP {prom} {help_}')
        lines.append(f'# TYPE {prom} gauge')
        for (n, labels), v in sorted(gauge_rows.items()):
            if n != name:
                continue
            if keys is None:
                if labels == ('dropped',):
                    lines.append(f'{prom} {v:g}')
                continue
            lines.append(f'{prom}{lbl(list(zip(keys, labels, strict=False)))} {v:g}')
    # Every worker samples the same Redis: report the latest (largest) reading, not a sum.
    for prom, label, help_ in (('kato_redis_memory_used_bytes', 'used_bytes', 'Redis used_memory'),
                               ('kato_redis_memory_max_bytes', 'max_bytes', 'Redis maxmemory (0: no limit)')):
        readings = [g[('redis_memory', (label,))] for g in per_worker.values() if ('redis_memory', (label,)) in g]
        if readings:
            lines.append(f'# HELP {prom} {help_}')
            lines.append(f'# TYPE {prom} gauge')
            lines.append(f'{prom} {max(readings):g}')
    lines.append('# HELP kato_workers Live worker processes reporting')
    lines.append('# TYPE kato_workers gauge')
    lines.append(f'kato_workers {len(per_worker)}')
    return '\n'.join(lines) + '\n'


def local_server_error_rate(counters: dict) -> float:
    """Server-error share of one worker's requests since it started."""
    total = _sum(counters, 'requests')
    return _sum(counters, 'requests', _server_error) / total if total else 0.0


def cache_stats_report(view: dict, interval: float) -> dict[str, Any]:
    """/cache/stats: the in-process caches, and the monitor's own health."""
    p = parse(view['totals'])
    per_worker = _worker_gauges(view)
    workers: dict[str, dict[str, Any]] = {}
    for worker, gauges in per_worker.items():
        workers[worker] = {
            'cache_generation': gauges.get(('cache_generation', ()), None),
            'queued_events': gauges.get(('monitor', ('queued',)), 0.0),
            'dropped_events': gauges.get(('monitor', ('dropped',)), 0.0),
            'flush_failures': gauges.get(('monitor', ('flush_failures',)), 0.0),
        }
    dropped = sum(w['dropped_events'] for w in workers.values())
    failures = sum(w['flush_failures'] for w in workers.values())
    generations = {w['cache_generation'] for w in workers.values() if w['cache_generation'] is not None}
    status = 'healthy'
    if view['scope'] == 'worker':
        status = 'local_only'
    elif dropped or len(generations) > 1:
        status = 'degraded'
    return {
        'cache_performance': {
            'scope': view['scope'],
            'counters_since': view.get('since'),
            'caches': caches_section(p['counters'], per_worker),
        },
        'cache_health': {
            'status': status,
            'scope': view['scope'],
            'live_workers': len(per_worker),
            'flush_interval_seconds': interval,
            'cache_generation': view.get('cache_generation', 0),
            'dropped_events': dropped,
            'flush_failures': failures,
            'workers': workers,
        },
    }


def pools_report(view: dict) -> dict[str, Any]:
    """/connection-pools: pool use and calls in flight, summed and per worker."""
    per_worker = _worker_gauges(view)
    total: dict[str, Any] = defaultdict(lambda: defaultdict(dict))
    inflight: dict[str, float] = defaultdict(float)
    workers: dict[str, Any] = {}
    for worker, gauges in per_worker.items():
        mine: dict[str, Any] = defaultdict(lambda: defaultdict(dict))
        mine_inflight: dict[str, float] = {}
        for (name, labels), value in gauges.items():
            if name == 'pool' and len(labels) == 3:
                store, client, kind = labels
                mine[store][client][kind] = value
                total[store][client][kind] = total[store][client].get(kind, 0.0) + value
            elif name == 'store_inflight' and labels:
                mine_inflight[labels[0]] = value
                inflight[labels[0]] += value
        workers[worker] = {'pools': _plain(mine), 'inflight': mine_inflight}
    return {
        'scope': view['scope'],
        'live_workers': len(per_worker),
        'total': {'pools': _plain(total), 'inflight': dict(inflight)},
        'workers': workers,
    }


def _percent(part: float, whole: float) -> int:
    return int(part / whole * 100) if whole > 0 else 0


def concurrency_report(view: dict, limit: int, warning: int, critical: int,
                       interval: float) -> dict[str, Any]:
    """/concurrency: requests in flight and peaks, summed and per worker.

    Each worker reports its numbers at every flush, so they are at most one
    flush interval old. uvicorn enforces the concurrency limit per worker, so
    the status follows the busiest worker, and the peak is the highest any live
    worker reached since it started.
    """
    workers: dict[str, dict[str, int]] = {}
    for worker, gauges in _worker_gauges(view).items():
        current = gauges.get(('concurrency', ('current',)))
        peak = gauges.get(('concurrency', ('peak',)))
        if current is None and peak is None:
            continue
        workers[worker] = {
            'concurrent_requests': int(current or 0),
            'peak_concurrent_requests': int(peak or 0),
            'utilization_percent': _percent(current or 0, limit),
        }
    total = sum(w['concurrent_requests'] for w in workers.values())
    busiest = max((w['concurrent_requests'] for w in workers.values()), default=0)
    peak = max((w['peak_concurrent_requests'] for w in workers.values()), default=0)

    status = 'healthy'
    if busiest >= critical:
        status = 'critical'
    elif busiest >= warning:
        status = 'warning'
    return {
        'status': status,
        'scope': view['scope'],
        'live_workers': len(workers),
        'flush_interval_seconds': interval,
        'current': {
            'concurrent_requests': total,
            'utilization_percent': _percent(total, limit * len(workers)),
            'busiest_worker': {'concurrent_requests': busiest,
                               'utilization_percent': _percent(busiest, limit)},
        },
        'peak': {'concurrent_requests': peak, 'utilization_percent': _percent(peak, limit)},
        'workers': workers,
    }


def processors_report(view: dict, local_stats: dict[str, Any], worker: str) -> dict[str, Any]:
    """/status processors: counts summed over the live workers, and this
    worker's own processor list (each worker keeps its own processor cache)."""
    per_worker = _worker_gauges(view)
    workers = {
        w: {'total_processors': int(g.get(('processors', ('count',)), 0)),
            'max_processors': int(g.get(('processors', ('max',)), 0))}
        for w, g in per_worker.items()
        if ('processors', ('count',)) in g
    }
    report = dict(local_stats or {})
    if workers:
        report['total_processors'] = sum(w['total_processors'] for w in workers.values())
        report['max_processors'] = sum(w['max_processors'] for w in workers.values())
    report['scope'] = view['scope']
    report['live_workers'] = len(workers)
    report['workers'] = workers
    report['processors_worker'] = worker
    return report


def sessions_report(view: dict, active_sessions: int, backend: str, redis_url: str) -> dict[str, Any]:
    """/status sessions: the sessions held in Redis, and sessions created and
    deleted by every worker since counters_since."""
    counters = parse(view['totals'])['counters']
    return {
        'total_sessions': active_sessions,
        'active_sessions': active_sessions,
        # Redis drops a session when its TTL runs out, so none is held expired.
        'expired_sessions': 0,
        'total_created': counters.get(('sessions', ('created',)), 0.0),
        'total_deleted': counters.get(('sessions', ('deleted',)), 0.0),
        'counters_since': view.get('since'),
        'scope': view['scope'],
        'backend': backend,
        'redis_url': redis_url,
    }


def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value
