"""H5 under store faults (stack-wide, so serial).

M3: a failing ClickHouse is counted as store errors and server errors; a
stalled one shows as a call in flight and as its real duration.
M7: with the monitor's own Redis keys write-denied, requests still succeed,
and once writes are allowed again every count arrives exactly once.
"""

import random
import threading
import time

import pytest
from fixtures.livestack import expect_fixed, pin_all_workers
from fixtures.monitoring import SETTLE, db, monitored_variant, op, prom_value, settle, wait_for

pytestmark = [pytest.mark.live, pytest.mark.bug("H5")]


@pytest.fixture(scope="module")
def mon(live_stack):
    with monitored_variant("h5-faults") as kato:
        yield kato


def learned_reader(mon, tag: str) -> str:
    """A session on a fresh node with one learned pattern and a matching STM."""
    node = f'test_mon_{tag}_{random.randrange(10**9)}'
    learner = mon.session(node)
    for symbol in ('fa', 'fb', 'fc'):
        assert mon.post(f'/sessions/{learner}/observe',
                        json={'strings': [symbol], 'vectors': [], 'emotives': {}}).status_code == 200
    assert mon.post(f'/sessions/{learner}/learn').status_code == 200
    reader = mon.session(node)
    for symbol in ('fa', 'fb'):
        assert mon.post(f'/sessions/{reader}/observe',
                        json={'strings': [symbol], 'vectors': [], 'emotives': {}}).status_code == 200
    return reader


def error_numbers(metrics):
    return (db(metrics, 'clickhouse', 'errors'),
            float((metrics.get('performance') or {}).get('total_errors', 0) or 0),
            op(metrics, 'learn', 'errors'))


def test_m3_a_failing_store_counts_as_store_and_server_errors(mon, faults):
    sid = mon.session(f'test_mon_m3e_{random.randrange(10**9)}')
    for symbol in ('ea', 'eb'):
        assert mon.post(f'/sessions/{sid}/observe',
                        json={'strings': [symbol], 'vectors': [], 'emotives': {}}).status_code == 200
    before = settle(lambda: error_numbers(mon.metrics()))

    with faults.clickhouse_revoke('INSERT', 'kato.patterns_data'):
        response = mon.post(f'/sessions/{sid}/learn')
    assert response.status_code >= 500, f"the revoked INSERT must fail the learn: {response.status_code}"

    after = wait_for(lambda: (n := error_numbers(mon.metrics())) and all(
        a > b for a, b in zip(n, before, strict=True)) and n, SETTLE) or error_numbers(mon.metrics())
    names = ('clickhouse errors', 'performance.total_errors', 'learn errors')
    deltas = {name: a - b for name, a, b in zip(names, after, before, strict=True)}
    expect_fixed('H5-M3', all(d >= 1 for d in deltas.values()),
                 f"a revoked INSERT must count as a store error and a server error: {deltas}")


def slow_clickhouse_calls(mon) -> float:
    """ClickHouse calls that took over 2.5 s (histogram +Inf minus le=2.5)."""
    prom = mon.prom()
    return (prom_value(prom, 'kato_store_duration_seconds_bucket', store='clickhouse', le='+Inf')
            - prom_value(prom, 'kato_store_duration_seconds_bucket', store='clickhouse', le='2.5'))


def inflight_clickhouse(mon) -> float:
    stats = mon.json('/connection-pools').get('pool_statistics') or {}
    return float(((stats.get('total') or {}).get('inflight') or {}).get('clickhouse', 0) or 0)


def test_m3_a_stalled_store_shows_in_flight_and_its_real_duration(mon, faults, live_stack):
    reader = learned_reader(mon, 'm3s')
    # The first prediction a worker serves after a learn drains ClickHouse's
    # async insert queue (ClickHouseWriter.ensure_visible). The drain runs on
    # the prediction's thread and gives up after 2 s (item 92), which would end
    # this prediction before its 3 s stall is recorded. So every worker
    # predicts once first, and the stalled call below is a search, which waits
    # out the stall on the prediction's thread.
    pinned = pin_all_workers(mon.url, live_stack.workers())
    try:
        for worker in pinned.values():
            assert worker.request('GET', f'/sessions/{reader}/predictions').status_code == 200
    finally:
        for worker in pinned.values():
            worker.close()
    before = settle(lambda: slow_clickhouse_calls(mon))
    result = {}

    def predict():
        result['response'] = mon.get(f'/sessions/{reader}/predictions')

    with faults.paused('clickhouse'):
        stalled = time.monotonic()
        thread = threading.Thread(target=predict)
        thread.start()
        # Another worker answers /connection-pools from the gauges the stalled
        # worker keeps flushing: its prediction waits on a thread, not on the
        # event loop.
        seen = wait_for(lambda: inflight_clickhouse(mon) >= 1, 4.0)
        time.sleep(max(0.0, 3.5 - (time.monotonic() - stalled)))
    thread.join(timeout=60)
    assert 'response' in result and result['response'].status_code == 200, result

    expect_fixed('H5-M3', bool(seen), "a ClickHouse call stalled for 3 s never showed as in flight")
    after = wait_for(lambda: slow_clickhouse_calls(mon) > before, SETTLE) and slow_clickhouse_calls(mon)
    expect_fixed('H5-M3', (after or before) - before >= 1,
                 f"the 3 s ClickHouse call must be recorded over 2.5 s (before {before}, after {after})")


def test_m7_denied_monitor_writes_never_fail_a_request_and_lose_nothing(mon, faults):
    sid = mon.session()
    base = settle(lambda: op(mon.metrics(), 'stm'))
    calls = 12

    with faults.redis_deny_writes('{kato:mon:' + mon.namespace + '}'):
        for _ in range(calls):
            response = mon.get(f'/sessions/{sid}/stm')
            assert response.status_code == 200, f"a request failed while the monitor could not flush: {response.text}"
        time.sleep(3)  # several flushes fail meanwhile and keep their payload
        during = op(mon.metrics(), 'stm')

    expect_fixed('H5-M7', during == base,
                 f"nothing can land while the monitor's writes are denied ({base} -> {during})")
    landed = wait_for(lambda: op(mon.metrics(), 'stm') == base + calls, SETTLE)
    final = settle(lambda: op(mon.metrics(), 'stm'))
    expect_fixed('H5-M7', bool(landed) and final == base + calls,
                 f"after the fault every request is counted exactly once: expected {base + calls}, got {final}")
