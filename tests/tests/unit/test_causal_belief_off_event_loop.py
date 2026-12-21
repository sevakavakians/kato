"""A prediction runs off the event loop.

Selecting candidates, matching them, reading their frequencies and metadata, and
scoring and ranking them are blocking: ClickHouse and Redis round trips and
seconds of CPU on a large node. They used to run on the event loop, so one large
prediction stalled every other request on that uvicorn worker, health checks
included.
"""

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from kato.searches import pattern_search
from kato.searches.pattern_search import run_in_thread
from kato.workers.pattern_processor import PredictionSettings

from .test_prediction_matching_golden import BATCH_SIZE, MAX_WORKERS, _digest, _make_searcher
from .test_prediction_scoring_order import LEARNED, STM, Node

SLOW_SECONDS = 0.3
TICK_SECONDS = 0.01
# Blocked, the loop would tick about once in the whole wait.
MIN_TICKS = (SLOW_SECONDS / TICK_SECONDS) / 3


def _ticks_while(coroutine):
    """Run coroutine as a task, counting event-loop ticks until it finishes."""
    async def scenario():
        ticks = 0
        task = asyncio.create_task(coroutine)
        while not task.done():
            await asyncio.sleep(TICK_SECONDS)
            ticks += 1
        return ticks, await task

    return asyncio.run(scenario())


# -- the searcher --------------------------------------------------------------

def _stm():
    return [['a1', 'b2'], ['c3']]


async def _causal_belief(searcher):
    stm = _stm()
    state = [symbol for event in stm for symbol in event]
    return await searcher.causalBeliefAsync(state, [], stm, MAX_WORKERS, BATCH_SIZE)


def test_the_event_loop_keeps_serving_while_a_prediction_matches(monkeypatch):
    expected = _digest(asyncio.run(_causal_belief(_make_searcher('token', 0.1, 'thread', monkeypatch))))

    real_match_batch = pattern_search._match_batch

    def slow_match_batch(*args, **kwargs):
        time.sleep(SLOW_SECONDS)
        return real_match_batch(*args, **kwargs)

    monkeypatch.setattr(pattern_search, '_match_batch', slow_match_batch)
    searcher = _make_searcher('token', 0.1, 'thread', monkeypatch)

    ticks, predictions = _ticks_while(_causal_belief(searcher))

    assert ticks >= MIN_TICKS, ticks
    assert _digest(predictions) == expected


def test_the_event_loop_keeps_serving_while_candidates_are_selected(monkeypatch):
    expected = _digest(asyncio.run(_causal_belief(_make_searcher('token', 0.1, 'thread', monkeypatch))))

    searcher = _make_searcher('token', 0.1, 'thread', monkeypatch)
    real_select = searcher.getCandidatesViaFilterPipeline

    def slow_select(state):
        time.sleep(SLOW_SECONDS)
        return real_select(state)

    searcher.getCandidatesViaFilterPipeline = slow_select

    ticks, predictions = _ticks_while(_causal_belief(searcher))

    assert ticks >= MIN_TICKS, ticks
    assert _digest(predictions) == expected


# -- predictPattern --------------------------------------------------------------

def _values(result):
    return [(p['name'], p['potential'], p['frequency']) for p in result.predictions]


def _predict(node, stm):
    stm = [sorted(event) for event in stm]
    state = [symbol for event in stm for symbol in event]
    settings = PredictionSettings(node, 100, 'potential', True)
    processor = node.processor()
    processor.superkb.id = processor.kb_id
    processor.superkb.node_max_persistence = lambda: 5
    return processor.predictPattern(state, stm_events=stm, settings=settings)


def test_the_event_loop_keeps_serving_while_predictions_are_scored():
    """The frequency read, after matching, is a Redis round trip per chunk."""
    expected = _values(asyncio.run(_predict(Node(LEARNED), STM)))

    node = Node(LEARNED)
    real_read = node.get_frequency_batch

    def slow_read(names, **kwargs):
        time.sleep(SLOW_SECONDS)
        return real_read(names, **kwargs)

    node.get_frequency_batch = slow_read

    ticks, result = _ticks_while(_predict(node, STM))

    assert ticks >= MIN_TICKS, ticks
    assert _values(result) == expected


def test_the_visibility_check_runs_on_the_predictions_thread():
    """The drain is a ClickHouse call: on the event loop a stalled ClickHouse
    held every request of the worker (item 92). On the thread it must leave the
    writer's client buffer alone, which learns fill and flush on the loop."""
    node = Node(LEARNED)
    seen = {}
    processor = node.processor()

    def recording_visibility(version, flush_client_buffer=True):
        seen['visibility'] = threading.current_thread()
        seen['flush_client_buffer'] = flush_client_buffer

    processor.superkb.clickhouse_writer = SimpleNamespace(ensure_visible=recording_visibility)
    real_select = node.causalBelief

    def recording_select(*args):
        seen['selection'] = threading.current_thread()
        return real_select(*args)

    node.causalBelief = recording_select
    stm = [sorted(event) for event in STM]
    settings = PredictionSettings(node, 100, 'potential', True)
    asyncio.run(processor.predictPattern(
        [s for event in stm for s in event], stm_events=stm, settings=settings))

    assert seen['visibility'] is not threading.main_thread()
    assert seen['flush_client_buffer'] is False
    assert seen['selection'] is not threading.main_thread()


def test_the_event_loop_keeps_serving_while_a_single_symbol_is_selected(monkeypatch):
    """The single-symbol path reads its candidates from ClickHouse directly."""
    rows = [('p_a', [['a'], ['b']], 2), ('p_ab', [['a', 'b'], ['c']], 3)]

    class SlowClickHouse:
        def query(self, sql, parameters):
            time.sleep(SLOW_SECONDS)
            return SimpleNamespace(result_rows=rows)

    monkeypatch.setattr('kato.storage.connection_manager.get_clickhouse_client', SlowClickHouse)
    node = Node([('p_a', [['a'], ['b']], 1), ('p_ab', [['a', 'b'], ['c']], 2)])

    ticks, result = _ticks_while(_predict(node, [['a']]))

    assert ticks >= MIN_TICKS, ticks
    assert sorted(p['name'] for p in result.predictions) == ['p_a', 'p_ab']


# -- run_in_thread -----------------------------------------------------------------

def test_a_cancelled_caller_waits_for_its_thread():
    """Else the session's next request could reach a searcher still in use."""
    finished = threading.Event()

    def work():
        time.sleep(SLOW_SECONDS)
        finished.set()

    async def scenario():
        task = asyncio.create_task(run_in_thread(work))
        await asyncio.sleep(TICK_SECONDS)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return finished.is_set()

    assert asyncio.run(scenario())


def test_an_error_in_the_thread_reaches_the_caller():
    def work():
        raise ValueError('boom')

    with pytest.raises(ValueError, match='boom'):
        asyncio.run(run_in_thread(work))
