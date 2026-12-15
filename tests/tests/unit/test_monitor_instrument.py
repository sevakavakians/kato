"""Store-call instrumentation records each call once, with its errors and time."""

import pytest
import redis
import redis.asyncio as aredis
from fixtures.endpoints import get_endpoints

from kato.monitoring import recorder
from kato.monitoring.instrument import instrument_clickhouse, instrument_redis
from kato.monitoring.recorder import RecorderState


@pytest.fixture(autouse=True)
def empty_queue():
    recorder._reset_for_tests()
    yield
    recorder._reset_for_tests()


def drained() -> RecorderState:
    state = RecorderState()
    state.drain()
    return state


class FakeClickHouse:
    """insert() runs a query of its own, as clickhouse-connect's does."""

    def __init__(self):
        self.queries = 0

    def query(self, sql):
        self.queries += 1
        if 'boom' in sql:
            raise RuntimeError('server said no')
        return 'rows'

    def command(self, sql):
        return 1

    def insert(self, table, rows):
        self.query(f'DESCRIBE TABLE {table}')
        return len(rows)


def test_clickhouse_calls_are_recorded_once_each():
    client = instrument_clickhouse(FakeClickHouse(), 'data')
    instrument_clickhouse(client, 'data')  # idempotent

    assert client.query('SELECT 1') == 'rows'
    assert client.insert('t', [1, 2]) == 2
    with pytest.raises(RuntimeError):
        client.query('SELECT boom')

    state = drained()
    assert client.queries == 3  # the insert's own DESCRIBE ran ...
    assert state.counters[('store_calls', ('clickhouse', 'data', 'query'))] == 2  # ... but is not a call
    assert state.counters[('store_calls', ('clickhouse', 'data', 'insert'))] == 1
    assert state.counters[('store_errors', ('clickhouse', 'data', 'query'))] == 1
    assert state.histograms[('store_seconds', ('clickhouse', 'data'))][-1] == 3
    assert state.levels[('store_inflight', ('clickhouse',))] == 0


def test_sync_redis_commands_and_pipelines_are_recorded():
    client = instrument_redis(redis.Redis.from_url(get_endpoints().redis_url), 'data')
    try:
        client.ping()
        client.get('test_monitor_instrument_absent')
        pipe = client.pipeline(transaction=False)
        pipe.get('a')
        pipe.get('b')
        pipe.execute()
        with pytest.raises(redis.ResponseError):
            client.execute_command('NOSUCHCOMMAND')
    finally:
        client.close()

    state = drained()
    assert state.counters[('store_calls', ('redis', 'data', 'PING'))] == 1
    assert state.counters[('store_calls', ('redis', 'data', 'GET'))] == 1
    assert state.counters[('store_calls', ('redis', 'data', 'PIPELINE'))] == 1
    assert state.counters[('store_errors', ('redis', 'data', 'NOSUCHCOMMAND'))] == 1
    assert state.levels[('store_inflight', ('redis',))] == 0


async def test_async_redis_commands_and_pipelines_are_recorded():
    client = instrument_redis(aredis.from_url(get_endpoints().redis_url), 'sessions')
    try:
        await client.ping()
        async with client.pipeline(transaction=False) as pipe:
            pipe.get('a')
            await pipe.execute()
    finally:
        await client.aclose()

    state = drained()
    assert state.counters[('store_calls', ('redis', 'sessions', 'PING'))] == 1
    assert state.counters[('store_calls', ('redis', 'sessions', 'PIPELINE'))] == 1
    assert state.histograms[('store_seconds', ('redis', 'sessions'))][-1] == 2


def test_none_is_left_alone():
    assert instrument_clickhouse(None) is None
    assert instrument_redis(None, 'data') is None


def test_an_answered_exception_is_a_call_but_not_an_error():
    from kato.monitoring.instrument import qdrant_answered, timed_call

    class NotFound(Exception):
        status_code = 404

    class ServerError(Exception):
        status_code = 500

    def raises(exc):
        raise exc

    for exc in (NotFound(), ServerError()):
        with pytest.raises(type(exc)):
            timed_call('qdrant', 'vectors', 'search', raises, exc, _answered=qdrant_answered)

    state = drained()
    assert state.counters[('store_calls', ('qdrant', 'vectors', 'search'))] == 2
    assert state.counters[('store_errors', ('qdrant', 'vectors', 'search'))] == 1  # only the 500
    assert state.levels[('store_inflight', ('qdrant',))] == 0
