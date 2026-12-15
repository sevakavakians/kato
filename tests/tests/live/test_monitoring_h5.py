"""H5: the monitoring routes report real numbers, the same from every worker.

M1 request counts are exact across 4 workers, seen from each; M2 store calls
are recorded; M4 the symbol table's reloads and hits are recorded, including a
reload another worker caused; M6 /cache/invalidate reaches every worker; M8
/metrics-prom agrees with /metrics, nothing is hard-coded, and /cache/stats
runs no SCAN.

One KATO variant for the module (its own monitoring namespace, 1 s flush).
"""

import random

import pytest
from fixtures.endpoints import redis_client
from fixtures.livestack import expect_fixed, pin_all_workers
from fixtures.monitoring import (
    SETTLE,
    cache,
    db,
    monitored_variant,
    op,
    prom_value,
    settle,
    wait_for,
)

pytestmark = [pytest.mark.live, pytest.mark.bug("H5")]


@pytest.fixture(scope="module")
def mon(live_stack):
    with monitored_variant("h5-monitor") as kato:
        yield kato


@pytest.fixture
def workers(mon, live_stack):
    pinned = pin_all_workers(mon.url, live_stack.workers())
    yield list(pinned.values())
    for worker in pinned.values():
        worker.close()


def ping(workers):
    for worker in workers:
        worker.request('GET', '/health')


def test_m1_request_counts_are_exact_and_the_same_from_every_worker(mon, workers):
    sid = mon.session()
    base = settle(lambda: op(mon.metrics(), 'stm'), keepalive=lambda: ping(workers))

    for i, worker in enumerate(workers):
        for _ in range(5 * (i + 1)):
            assert worker.request('GET', f'/sessions/{sid}/stm').status_code == 200
    expected = base + sum(5 * (i + 1) for i in range(len(workers)))

    def seen():
        return [op(w.request('GET', '/metrics').json(), 'stm') for w in workers]

    counts = wait_for(lambda: (c := seen()) and all(x == expected for x in c) and c, SETTLE) or seen()
    expect_fixed('H5-M1', counts == [expected] * len(workers),
                 f"every worker must report {expected} stm requests, they report {counts}")

    prom = mon.prom()
    total = prom_value(prom, 'kato_requests_total', op='stm', status='200')
    inf = prom_value(prom, 'kato_request_duration_seconds_bucket', op='stm', le='+Inf')
    count = prom_value(prom, 'kato_request_duration_seconds_count', op='stm')
    expect_fixed('H5-M1', total == inf == count == expected,
                 f"/metrics-prom: requests {total}, histogram +Inf {inf}, count {count}; expected {expected}")

    # Still exact after several more flushes: nothing is counted twice.
    again = settle(lambda: op(mon.metrics(), 'stm'))
    expect_fixed('H5-M1', again == expected, f"stm count drifted to {again} (expected {expected})")


STORES = ('clickhouse', 'qdrant', 'redis')


def store_numbers(metrics):
    return tuple((db(metrics, s), db(metrics, s, 'errors')) for s in STORES)


def test_m2_store_calls_are_recorded_for_a_learn_with_vectors(mon):
    settle(lambda: store_numbers(mon.metrics()))
    before = mon.metrics()
    sid = mon.session()
    for i in range(3):
        vector = [random.random() for _ in range(4)]
        response = mon.post(f'/sessions/{sid}/observe',
                            json={'strings': [f'm2_{i}'], 'vectors': [vector], 'emotives': {}})
        assert response.status_code == 200, response.text
    assert mon.post(f'/sessions/{sid}/learn').status_code == 200
    settle(lambda: store_numbers(mon.metrics()))
    after = mon.metrics()

    deltas = {store: db(after, store) - db(before, store) for store in ('clickhouse', 'qdrant', 'redis')}
    expect_fixed('H5-M2', all(d > 0 for d in deltas.values()),
                 f"a learn with vectors must record calls to every store, deltas {deltas}")
    errors = {store: db(after, store, 'errors') - db(before, store, 'errors') for store in deltas}
    expect_fixed('H5-M2', errors == dict.fromkeys(deltas, 0), f"no store call failed, yet errors {errors}")
    times = {store: db(after, store, 'avg_response_time') for store in deltas}
    expect_fixed('H5-M2', all(t > 0 for t in times.values()), f"store times must be measured: {times}")
    clients = set(((after.get('databases') or {}).get('redis') or {}).get('by_client', {}))
    expect_fixed('H5-M2', {'data', 'sessions'} <= clients, f"Redis calls by client: {sorted(clients)}")


def test_m4_symbol_table_hits_and_reloads_are_recorded(mon, workers):
    node = f"test_mon_m4_{random.randrange(10**9)}"
    first, other = workers[0], workers[1]
    learner = mon.session(node)
    for symbol in ('m4a', 'm4b', 'm4c'):
        assert other.request('POST', f'/sessions/{learner}/observe',
                             json={'strings': [symbol], 'vectors': [], 'emotives': {}}).status_code == 200
    assert other.request('POST', f'/sessions/{learner}/learn').status_code == 200

    def symbol_events(metrics):
        return (metrics.get('caches') or {}).get('symbol_table') or {}

    settle(lambda: symbol_events(mon.metrics()), keepalive=lambda: ping(workers))
    before = mon.metrics()

    # An observe computes predictions too: the first one loads this worker's
    # table for the node.
    reader = mon.session(node)
    for symbol in ('m4a', 'm4b'):
        assert first.request('POST', f'/sessions/{reader}/observe',
                             json={'strings': [symbol], 'vectors': [], 'emotives': {}}).status_code == 200

    def predict():
        response = first.request('GET', f'/sessions/{reader}/predictions')
        assert response.status_code == 200, response.text
        assert response.json().get('predictions'), "the learned pattern must be predicted"

    predict()   # served from the table the observes loaded
    predict()
    # Another worker learns: the node's stats version moves, so this worker's
    # cached table is stale although this worker invalidated nothing.
    for symbol in ('m4x', 'm4y'):
        other.request('POST', f'/sessions/{learner}/observe',
                      json={'strings': [symbol], 'vectors': [], 'emotives': {}})
    assert other.request('POST', f'/sessions/{learner}/learn').status_code == 200
    predict()
    settle(lambda: symbol_events(mon.metrics()), keepalive=lambda: ping(workers))
    after = mon.metrics()

    hits = cache(after, 'symbol_table', 'hit') - cache(before, 'symbol_table', 'hit')
    version = (cache(after, 'symbol_table', 'reload_version')
               - cache(before, 'symbol_table', 'reload_version'))
    loads = sum(cache(after, 'symbol_table', e) - cache(before, 'symbol_table', e)
                for e in ('reload_cold', 'reload_invalidated', 'reload_version'))
    expect_fixed('H5-M4', hits >= 1, f"the second prediction must be a symbol-table hit (hits {hits})")
    expect_fixed('H5-M4', version >= 1,
                 f"another worker's learn must cause a version reload here (reload_version {version})")
    expect_fixed('H5-M4', loads >= 2, f"two loads expected (first use, then the version change): {loads}")


def test_m6_cache_invalidate_reaches_every_worker(mon, workers):
    node = f"test_mon_m6_{random.randrange(10**9)}"
    learner = mon.session(node)
    for symbol in ('m6a', 'm6b'):
        mon.post(f'/sessions/{learner}/observe', json={'strings': [symbol], 'vectors': [], 'emotives': {}})
    assert mon.post(f'/sessions/{learner}/learn').status_code == 200
    reader = mon.session(node)
    mon.post(f'/sessions/{reader}/observe', json={'strings': ['m6a'], 'vectors': [], 'emotives': {}})
    for worker in workers:  # every worker caches a searcher for the session
        assert worker.request('GET', f'/sessions/{reader}/predictions').status_code == 200

    def invalidations(metrics):
        return (metrics.get('caches') or {}).get('invalidation') or {}

    settle(lambda: invalidations(mon.metrics()), keepalive=lambda: ping(workers))
    before = mon.metrics()

    response = mon.post('/cache/invalidate')
    assert response.status_code == 200, response.text
    generation = response.json().get('generation')
    expect_fixed('H5-M6', isinstance(generation, int) and generation >= 1,
                 f"/cache/invalidate must return the new cache generation: {response.json()}")

    def generations():
        health = mon.json('/cache/stats').get('cache_health') or {}
        return {w: v.get('cache_generation') for w, v in (health.get('workers') or {}).items()}

    applied = wait_for(lambda: (g := generations()) and len(g) == len(workers)
                       and all(v == generation for v in g.values()) and g, SETTLE) or generations()
    expect_fixed('H5-M6', len(applied) == len(workers) and all(v == generation for v in applied.values()),
                 f"every worker must apply generation {generation}: {applied}")

    after = mon.metrics()
    applied_count = cache(after, 'invalidation', 'applied') - cache(before, 'invalidation', 'applied')
    dropped = cache(after, 'invalidation', 'entries_dropped') - cache(before, 'invalidation', 'entries_dropped')
    entries = cache(after, 'session_searcher', 'entries')
    expect_fixed('H5-M6', applied_count == len(workers),
                 f"each worker applies the invalidation once: {applied_count}")
    expect_fixed('H5-M6', dropped >= len(workers), f"each worker held a searcher to drop: {dropped}")
    expect_fixed('H5-M6', entries == 0, f"no session searcher may survive the invalidation: {entries}")


def test_m8_prometheus_agrees_nothing_is_hard_coded_and_cache_stats_never_scans(mon):
    sid = mon.session()
    base = settle(lambda: op(mon.metrics(), 'get_config'))
    for _ in range(9):
        assert mon.get(f'/sessions/{sid}/config').status_code == 200
    expected = base + 9
    wait_for(lambda: op(mon.metrics(), 'get_config') == expected, SETTLE)
    metrics = mon.metrics()
    prom = mon.prom()
    pairs = {
        '/metrics count': op(metrics, 'get_config'),
        'prom requests': prom_value(prom, 'kato_requests_total', op='get_config'),
        'prom histogram count': prom_value(prom, 'kato_request_duration_seconds_count', op='get_config'),
    }
    expect_fixed('H5-M8', set(pairs.values()) == {expected}, f"expected {expected} everywhere: {pairs}")

    pools = mon.json('/connection-pools')
    hard_coded = {'connection_optimization', 'performance_improvements'} & set(pools)
    expect_fixed('H5-M8', not hard_coded, f"/connection-pools still returns hard-coded blocks {hard_coded}")
    stats = pools.get('pool_statistics') or {}
    expect_fixed('H5-M8', 'inflight' in (stats.get('total') or {}),
                 f"/connection-pools must report calls in flight: {sorted(stats)}")

    r = redis_client()

    def scans() -> int:
        return int(r.info('commandstats').get('cmdstat_scan', {}).get('calls', 0))

    before = scans()
    for _ in range(20):
        assert mon.get('/cache/stats').status_code == 200
    expect_fixed('H5-M8', scans() == before, f"20 /cache/stats calls ran {scans() - before} SCANs")
