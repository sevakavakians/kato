"""Helpers for the monitoring live tests (tests/tests/live/test_monitoring_h5*.py).

Each test module runs its own KATO variant (4 workers, same image and stores as
the live-test KATO) with its own monitoring namespace, a 1 s flush and no
/metrics response cache, so its numbers are its own and arrive within seconds.

Every read is defensive (.get with defaults): on a build without real
monitoring the tests must fail on their expect_fixed checks, not on a KeyError.
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from typing import Any

import requests
from fixtures.endpoints import redis_client
from fixtures.livestack import kato_variant, new_node

FLUSH_SECONDS = 1.0
SETTLE = 6.0  # seconds within which a flushed number must be visible


class MonitoredKato:
    def __init__(self, base_url: str, namespace: str):
        self.url = base_url
        self.namespace = namespace
        self.http = requests.Session()

    def get(self, path: str, **params: Any) -> requests.Response:
        return self.http.get(self.url + path, params=params or None, timeout=30)

    def post(self, path: str, **kwargs: Any) -> requests.Response:
        return self.http.post(self.url + path, timeout=60, **kwargs)

    def json(self, path: str, **params: Any) -> dict:
        response = self.get(path, **params)
        assert response.status_code == 200, f"{path}: {response.status_code} {response.text[:300]}"
        return response.json()

    def metrics(self) -> dict:
        return self.json('/metrics')

    def session(self, node_id: str | None = None) -> str:
        response = self.post('/sessions', json={'node_id': node_id or new_node('test_mon')})
        assert response.status_code == 200, response.text
        return response.json()['session_id']

    def prom(self) -> str:
        response = self.get('/metrics-prom')
        assert response.status_code == 200, response.text
        return response.text


def op(metrics: dict, name: str, field: str = 'count') -> float:
    """performance.by_operation[name][field], 0 when absent."""
    return float(((metrics.get('performance') or {}).get('by_operation') or {})
                 .get(name, {}).get(field, 0) or 0)


def db(metrics: dict, store: str, field: str = 'operations') -> float:
    return float(((metrics.get('databases') or {}).get(store) or {}).get(field, 0) or 0)


def cache(metrics: dict, name: str, event: str) -> float:
    return float(((metrics.get('caches') or {}).get(name) or {}).get(event, 0) or 0)


def prom_value(text: str, metric: str, **labels: str) -> float:
    """Sum of a Prometheus sample over every series carrying `labels`."""
    total = 0.0
    for line in text.splitlines():
        if not line.startswith(metric + '{') and line.split(' ')[0] != metric:
            continue
        name_labels, _, value = line.rpartition(' ')
        name = name_labels.split('{', 1)[0]
        if name != metric:
            continue
        found = dict(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', name_labels))
        if all(found.get(k) == v for k, v in labels.items()):
            total += float(value)
    return total


def wait_for(fn: Callable[[], Any], timeout: float = SETTLE, interval: float = 0.25) -> Any:
    """fn() once it is truthy, or its last value at the deadline."""
    deadline = time.monotonic() + timeout
    while True:
        value = fn()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(interval)


def settle(fn: Callable[[], Any], seconds: float = FLUSH_SECONDS * 2.5, timeout: float = 30.0,
           keepalive: Callable[[], Any] | None = None) -> Any:
    """fn() once two reads `seconds` apart agree (pending flushes have landed).

    fn must return only the numbers being compared, not a whole response:
    a timestamp or uptime field never agrees. Gives up at `timeout`.
    keepalive runs at every read, to keep pinned worker connections from
    idling past uvicorn's keep-alive.
    """
    deadline = time.monotonic() + timeout
    last = fn()
    while True:
        if keepalive is not None:
            keepalive()
        time.sleep(seconds)
        value = fn()
        if value == last or time.monotonic() > deadline:
            return value
        last = value


def purge_namespace(namespace: str) -> None:
    r = redis_client()
    keys = list(r.scan_iter(match='{kato:mon:' + namespace + '}*', count=1000))
    if keys:
        r.delete(*keys)


@contextmanager
def monitored_variant(name: str, **env: str):
    namespace = f"test_mon_{name.replace('-', '_')}_{uuid.uuid4().hex[:6]}"
    env = {'KATO_MONITOR_NAMESPACE': namespace, 'KATO_MONITOR_FLUSH_SECONDS': str(FLUSH_SECONDS),
           'METRICS_CACHE_TTL_SECONDS': '0', **env}
    with kato_variant(name, **env) as url:
        try:
            yield MonitoredKato(url, namespace)
        finally:
            purge_namespace(namespace)
