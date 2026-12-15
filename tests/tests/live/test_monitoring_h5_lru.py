"""H5 M5: processor and session-searcher LRU evictions are recorded.

A KATO variant with tiny limits (KATO_MAX_PROCESSORS=2,
KATO_SESSION_SEARCHER_CACHE_SIZE=2): one worker serving four nodes, and four
sessions of one node, must evict, and the evictions must be counted.
"""

import random

import pytest
from fixtures.livestack import expect_fixed, pin_all_workers
from fixtures.monitoring import cache, monitored_variant, settle

pytestmark = [pytest.mark.live, pytest.mark.bug("H5")]

LIMIT = 2


@pytest.fixture(scope="module")
def mon(live_stack):
    with monitored_variant("h5-lru", KATO_MAX_PROCESSORS=str(LIMIT),
                           KATO_SESSION_SEARCHER_CACHE_SIZE=str(LIMIT)) as kato:
        yield kato


@pytest.fixture
def worker(mon, live_stack):
    pinned = pin_all_workers(mon.url, live_stack.workers())
    chosen = next(iter(pinned.values()))
    yield chosen
    for w in pinned.values():
        w.close()


def observe(worker, sid, symbol):
    response = worker.request('POST', f'/sessions/{sid}/observe',
                              json={'strings': [symbol], 'vectors': [], 'emotives': {}})
    assert response.status_code == 200, response.text


def events(mon, name):
    return (mon.metrics().get('caches') or {}).get(name) or {}


def test_m5_processor_evictions_are_counted(mon, worker, live_stack):
    settle(lambda: events(mon, 'processor'), keepalive=lambda: worker.request('GET', '/health'))
    before = mon.metrics()
    tag = random.randrange(10**9)
    for i in range(LIMIT + 2):  # four nodes on one worker holding at most two
        observe(worker, mon.session(f'test_mon_m5p_{tag}_{i}'), 'p')
    settle(lambda: events(mon, 'processor'), keepalive=lambda: worker.request('GET', '/health'))
    after = mon.metrics()

    evicted = cache(after, 'processor', 'evict') - cache(before, 'processor', 'evict')
    expect_fixed('H5-M5', evicted >= 2, f"4 nodes on a worker holding 2 must evict at least 2: {evicted}")
    limit = (after.get('processor_manager') or {}).get('max_processors')
    expect_fixed('H5-M5', limit == LIMIT * live_stack.workers(),
                 f"max_processors must be KATO_MAX_PROCESSORS per live worker: {limit}")


def test_m5_session_searcher_evictions_are_counted(mon, worker):
    node = f'test_mon_m5s_{random.randrange(10**9)}'
    learner = mon.session(node)
    for symbol in ('s1', 's2'):
        observe(worker, learner, symbol)
    assert worker.request('POST', f'/sessions/{learner}/learn').status_code == 200

    settle(lambda: events(mon, 'session_searcher'), keepalive=lambda: worker.request('GET', '/health'))
    before = mon.metrics()
    for _ in range(LIMIT + 2):  # four sessions of one node, two searchers kept
        sid = mon.session(node)
        observe(worker, sid, 's1')
        assert worker.request('GET', f'/sessions/{sid}/predictions').status_code == 200
    settle(lambda: events(mon, 'session_searcher'), keepalive=lambda: worker.request('GET', '/health'))
    after = mon.metrics()

    misses = cache(after, 'session_searcher', 'miss') - cache(before, 'session_searcher', 'miss')
    evicted = cache(after, 'session_searcher', 'evict') - cache(before, 'session_searcher', 'evict')
    expect_fixed('H5-M5', misses >= LIMIT + 2, f"four new sessions are four misses: {misses}")
    expect_fixed('H5-M5', evicted >= 2, f"a cache of 2 holding 4 sessions must evict at least 2: {evicted}")
