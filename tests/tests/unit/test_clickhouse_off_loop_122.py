"""Backlog item 122 (DECISION-101): store calls run off the event loop.

The learn (Qdrant, ClickHouse and Redis writes), the observe path's read of the
node configuration and GET /pattern's reads ran on the worker's event loop, so
a stalled store held every request of the worker, /health included. They run
in threads now, so learns run concurrently on one worker; the ClickHouse
writer no longer shares a client-side buffer between them.
"""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import Mock

from kato.searches.pattern_search import PatternSearcher
from kato.storage.clickhouse_writer import ClickHouseWriter
from kato.workers.kato_processor import KatoProcessor
from kato.workers.observation_processor import ObservationProcessor


class _RecordingClient:
    """A ClickHouse client that records every inserted row's pattern name."""

    def __init__(self):
        self.names = []
        self.started = threading.Barrier(8)

    def insert(self, table, rows, column_names, settings):
        index = column_names.index('name')
        if len(rows) == 1:
            self.started.wait(timeout=5)  # every caller is inside insert at once
        self.names.extend(row[index] for row in rows)


def _writer() -> ClickHouseWriter:
    writer = ClickHouseWriter.__new__(ClickHouseWriter)
    writer.kb_id = 'test_kb'
    writer.batch_size = 1
    writer.max_buffer_size = 10
    writer._write_buffer = []
    writer._column_names = None
    writer.client = _RecordingClient()
    writer._prepare_row = lambda pattern: {'kb_id': 'test_kb', 'name': pattern.name}
    return writer


def test_concurrent_unbuffered_writes_insert_each_row_once():
    writer = _writer()
    patterns = [SimpleNamespace(name=f"p{i}") for i in range(8)]
    threads = [threading.Thread(target=writer.write_pattern, args=(p,)) for p in patterns]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert sorted(writer.client.names) == sorted(p.name for p in patterns)
    assert writer._write_buffer == [], "an unbuffered write must not use the shared buffer"


def test_a_failed_unbuffered_write_leaves_nothing_to_send_later():
    writer = _writer()
    writer.client = Mock()
    writer.client.insert.side_effect = OSError("ClickHouse is down")
    try:
        writer.write_pattern(SimpleNamespace(name="p"))
    except OSError:
        pass
    assert writer._write_buffer == [] and not writer.has_pending


def test_the_learn_runs_off_the_event_loop():
    seen = {}

    def learn_pattern_from(stm, emotives, metadata):
        seen['thread'] = threading.get_ident()
        return 'PTRN|x'

    processor = KatoProcessor.__new__(KatoProcessor)
    processor.pattern_operations = SimpleNamespace(learn_pattern_from=learn_pattern_from)
    state = SimpleNamespace(stm=[['a'], ['b']], emotives_accumulator=[], metadata_accumulator=[])

    async def scenario():
        seen['loop'] = threading.get_ident()
        return await processor.learn(session_state=state)

    assert asyncio.run(scenario()) == 'PTRN|x'
    assert seen['thread'] != seen['loop']


def test_the_auto_learn_runs_off_the_event_loop():
    seen = {}

    def learn_pattern_from(stm, emotives, metadata, persistence=None):
        seen['thread'] = threading.get_ident()
        return 'PTRN|x'

    processor = ObservationProcessor.__new__(ObservationProcessor)
    processor.pattern_operations = SimpleNamespace(learn_pattern_from=learn_pattern_from)

    async def scenario():
        seen['loop'] = threading.get_ident()
        return await processor.check_auto_learning([['a'], ['b']], [], [], 2, 'CLEAR')

    assert asyncio.run(scenario()) == ('PTRN|x', [], True, None)
    assert seen['thread'] != seen['loop']


def test_the_pattern_count_is_counted_not_incremented():
    searcher = PatternSearcher.__new__(PatternSearcher)
    searcher.patterns_cache = {}
    searcher.patterns_count = 0
    searcher.assignNewlyLearnedToWorkers(0, 'PTRN|a', ['a'])
    searcher.assignNewlyLearnedToWorkers(0, 'PTRN|a', ['a'])  # a re-learn
    assert searcher.patterns_count == 1
    searcher.delete_pattern('PTRN|a')
    assert searcher.patterns_count == 0


def test_search_sync_works_on_the_loop_and_on_a_thread():
    """Clear-all builds a new search engine, now on a thread (item 122). The
    engine used to capture that thread's idle event loop and run it inside
    uvicorn's running loop on the next observe's search: "Cannot run the event
    loop while another loop is running", a 500. search_sync no longer depends
    on where the engine was built."""
    from unittest.mock import AsyncMock

    from kato.searches.vector_search_engine import VectorSearchEngine

    engine = VectorSearchEngine.__new__(VectorSearchEngine)
    engine.store = SimpleNamespace(search=AsyncMock(return_value=[]))
    engine.collection_name = 'vectors_test'
    engine.config = SimpleNamespace(backend='qdrant')
    engine.total_searches = 0
    engine.total_search_time = 0.0

    found = {}
    thread = threading.Thread(target=lambda: found.setdefault('thread', engine.search_sync([0.1, 0.2])))
    thread.start()
    thread.join(timeout=10)

    async def on_the_loop():
        return engine.search_sync([0.1, 0.2])

    found['loop'] = asyncio.run(on_the_loop())
    assert found == {'thread': [], 'loop': []}
    assert engine.store.search.await_count == 2
