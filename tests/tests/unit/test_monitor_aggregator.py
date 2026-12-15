"""The monitor's cross-worker aggregation, against the test Redis.

Each test uses its own namespace, so its keys are its own, and removes them.
"""

import uuid

import pytest
import redis.asyncio as aredis
from fixtures.endpoints import get_endpoints

from kato.monitoring import recorder
from kato.monitoring.aggregator import Aggregator, counter_field
from kato.monitoring.recorder import RecorderState


@pytest.fixture
async def client():
    c = aredis.from_url(get_endpoints().redis_url, decode_responses=True)
    yield c
    await c.aclose()


@pytest.fixture
async def namespace(client):
    ns = f'test_mon_{uuid.uuid4().hex[:10]}'
    yield ns
    keys = [k async for k in client.scan_iter(match='{kato:mon:' + ns + '}*')]
    if keys:
        await client.delete(*keys)


@pytest.fixture(autouse=True)
def empty_queue():
    recorder._reset_for_tests()
    yield
    recorder._reset_for_tests()


def make(client, namespace, state=None):
    return Aggregator(state or RecorderState(), lambda: client, namespace=namespace, interval=1)


async def test_a_flush_lands_once_and_reads_back(client, namespace):
    state = RecorderState()
    agg = make(client, namespace, state)
    recorder.inc('requests', ('observe', '200'), 3)
    recorder.observe('request_seconds', ('observe',), 0.004)
    recorder.observe('request_seconds', ('observe',), 0.2)
    state.drain()

    assert await agg.flush(gauges={'g|processors|': 2}) == 0
    view = await agg.read()

    totals = view['totals']
    assert totals[counter_field('requests', ('observe', '200'))] == 3
    assert totals['hn|request_seconds|observe'] == 2
    assert totals['hs|request_seconds|observe'] == pytest.approx(0.204)
    assert totals['h|request_seconds|observe|2'] == 1   # 2.5-5 ms
    assert totals['h|request_seconds|observe|7'] == 1   # 100-250 ms
    assert view['workers'] == {agg.worker: {'g|processors|': 2.0}}
    assert view['since'] is not None

    # Nothing new: a second flush adds nothing.
    await agg.flush()
    assert (await agg.read())['totals'] == totals


async def test_a_repeated_sequence_number_is_not_counted_twice(client, namespace):
    state = RecorderState()
    agg = make(client, namespace, state)
    recorder.inc('requests', ('learn', '200'), 5)
    state.drain()

    # Apply the same payload twice, as a retry after a lost reply would.
    real_eval = agg._eval
    sent = []

    async def capture(c, args):
        sent.append(list(args))
        return await real_eval(c, args)

    agg._eval = capture
    await agg.flush()
    await real_eval(client, sent[0])

    totals = (await agg.read())['totals']
    assert totals[counter_field('requests', ('learn', '200'))] == 5


async def test_a_failed_flush_is_resent_unchanged_and_counted_once(client, namespace):
    state = RecorderState()
    agg = make(client, namespace, state)
    real_eval = agg._eval
    calls = {'n': 0}

    async def flaky(c, args):
        calls['n'] += 1
        if calls['n'] == 1:
            await real_eval(c, args)          # applied ...
            raise ConnectionError('reply lost')  # ... but the reply never arrives
        return await real_eval(c, args)

    agg._eval = flaky
    recorder.inc('requests', ('observe', '200'), 4)
    state.drain()
    assert await agg.flush() is None
    assert agg.failures == 1

    recorder.inc('requests', ('observe', '200'), 1)  # recorded while the flush was failing
    state.drain()
    await agg.flush()   # resends the first payload unchanged: a repeat, skipped
    await agg.flush()   # then the new event

    totals = (await agg.read())['totals']
    assert totals[counter_field('requests', ('observe', '200'))] == 5


async def test_two_workers_add_up(client, namespace):
    a, b = RecorderState(), RecorderState()
    agg_a, agg_b = make(client, namespace, a), make(client, namespace, b)
    recorder.inc('requests', ('observe', '200'), 2)
    a.drain()
    recorder.inc('requests', ('observe', '200'), 7)
    b.drain()
    await agg_a.flush(gauges={'g|processors|': 1})
    await agg_b.flush(gauges={'g|processors|': 3})

    view = await agg_a.read()
    assert view['totals'][counter_field('requests', ('observe', '200'))] == 9
    assert sorted(view['workers']) == sorted([agg_a.worker, agg_b.worker])


async def test_series_buckets_hold_counters_and_resource_samples(client, namespace):
    state = RecorderState()
    agg = make(client, namespace, state)
    recorder.inc('requests', ('observe', '200'), 2)
    recorder.observe('request_seconds', ('observe',), 0.01)
    state.drain()
    await agg.flush(samples={'kato_cpu_usage_percent': 12.5})

    series = await agg.read_series(10)
    assert len(series) == 1
    timestamp, fields = series[0]
    assert timestamp % 10 == 0
    assert fields[counter_field('requests', ('observe', '200'))] == 2
    assert fields['hn|request_seconds|observe'] == 1
    assert fields['r|kato_cpu_usage_percent'] == 12.5
    assert not any(f.startswith('h|') for f in fields), "bucket counts stay in the totals"

    coarse = await agg.read_series(120)
    assert coarse[0][1][counter_field('requests', ('observe', '200'))] == 2


async def test_the_cache_generation_comes_back_with_every_flush(client, namespace):
    agg = make(client, namespace)
    assert await agg.flush() == 0
    assert await agg.bump_cache_generation() == 1
    assert await agg.flush() == 1


async def test_without_redis_nothing_is_sent_or_read():
    agg = Aggregator(RecorderState(), lambda: None, namespace='unused', interval=1)
    assert await agg.flush() is None
    assert await agg.read() is None
    assert await agg.read_series(10) is None
