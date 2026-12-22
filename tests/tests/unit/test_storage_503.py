"""Backlog items 89 and 90 (DECISION-073): a ClickHouse failure is a 503.

The documented contract: when a store cannot answer, the request fails with
StorageError (503 STORAGE_ERROR, recoverable, nothing durable happened, safe to
retry).

89: prediction reads broke it. The candidate read returned an empty set when
ClickHouse could not answer (200, no predictions); the emotives read returned
nothing (200, predictions without emotives); and predictPattern re-raised any
error as a bare Exception (500).

90: a learn whose patterns_data insert was refused answered 500. A plain 503
would not have been honest either: the new-pattern claim stayed in Redis (a
retry would count the pattern twice) and the failed row stayed in the writer's
buffer (the next learn on that worker would write it).
"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kato.exceptions import StorageError
from kato.filters.base import PatternFilter
from kato.filters.executor import FilterPipelineExecutor
from kato.informatics.knowledge_base import SuperKnowledgeBase
from kato.representations.pattern import Pattern
from kato.storage.clickhouse_writer import ClickHouseWriter
from kato.storage.metadata_router import MetadataRouter

# -- item 89: the candidate read ---------------------------------------------


class Result:
    def __init__(self, rows):
        self.column_names = ['name', 'pattern_data', 'length']
        self.result_rows = rows


class ClickHouse:
    """Answers with `rows`, or raises for the queries `fails` says."""

    def __init__(self, rows=(), fails=lambda query, params: False):
        self.rows = list(rows)
        self.fails = fails
        self.queries = []

    def query(self, query, parameters=None):
        self.queries.append(query)
        if self.fails(query, parameters or {}):
            raise RuntimeError("SELECT privilege revoked")
        return Result(self.rows)


ROWS = [('p1', [['alpha'], ['beta']], 2), ('p2', [['alpha'], ['gamma']], 2)]


def executor(clickhouse, pipeline=()):
    config = SimpleNamespace(filter_pipeline=list(pipeline),
                             max_candidates_per_stage=100000)
    return FilterPipelineExecutor(
        config=config, state=['alpha', 'beta'], clickhouse_client=clickhouse,
        redis_client=None, kb_id='kb', recall_threshold=0.1, use_token_matching=True,
    )


def test_unreadable_patterns_raise_storage_error():
    ch = ClickHouse(fails=lambda q, p: True)
    with pytest.raises(StorageError) as exc_info:
        executor(ch).execute_pipeline()
    error = exc_info.value
    assert error.context['storage_type'] == 'clickhouse'
    assert error.context['operation'] == 'read patterns_data'
    assert error.recoverable is True
    assert len(ch.queries) == 2, "the bounded query, then its unbounded retry"


def test_a_failed_bounded_query_still_retries_unbounded():
    ch = ClickHouse(ROWS, fails=lambda q, p: 'hasAny' in q)
    assert executor(ch).execute_pipeline() == {'p1', 'p2'}


class FailingDbFilter(PatternFilter):
    """A database stage whose own query fails."""

    def is_database_filter(self):
        return True

    def is_hybrid_filter(self):
        return False

    def get_db_query(self):
        return "SELECT name, pattern_data, length FROM patterns_data WHERE broken = 1"

    def get_query_parameters(self):
        return {}

    def filter_python(self, candidates, patterns_cache):
        return candidates

    def get_filter_name(self):
        return 'failing'


@pytest.fixture
def failing_filter():
    FilterPipelineExecutor.register_filter('failing_test_stage', FailingDbFilter)
    yield 'failing_test_stage'
    FilterPipelineExecutor.FILTER_REGISTRY.pop('failing_test_stage', None)


def test_a_failing_filter_stage_still_fails_open(failing_filter):
    """Unchanged: a stage that fails filters nothing, and the request goes on."""
    ch = ClickHouse(ROWS, fails=lambda q, p: 'broken' in q)
    assert executor(ch, [failing_filter]).execute_pipeline() == {'p1', 'p2'}


def test_a_failing_stage_with_unreadable_patterns_raises(failing_filter):
    ch = ClickHouse(fails=lambda q, p: True)
    with pytest.raises(StorageError):
        executor(ch, [failing_filter]).execute_pipeline()


def test_a_failed_chunk_is_raised_not_skipped():
    """Skipped, the chunk's candidates vanished; raised, the stage fails open."""
    ch = ClickHouse(ROWS, fails=lambda q, p: 'p2' in p.get('candidate_names', ()))
    ex = executor(ch)
    with pytest.raises(RuntimeError):
        ex._execute_chunked_query(
            "SELECT name, pattern_data, length FROM patterns_data WHERE kb_id = %(kb_id)s",
            "kb_id = %(kb_id)s", ['p1', 'p2'], 1, {'kb_id': 'kb'})


# -- item 89: the emotives read ------------------------------------------------


def router():
    clickhouse = Mock()
    clickhouse.get_pattern_metadata_batch.return_value = {}
    redis = Mock()
    redis.get_frequency_batch.return_value = {}
    return MetadataRouter('kb', redis, clickhouse), clickhouse


def test_metadata_batch_is_lenient_by_default():
    r, clickhouse = router()
    r.get_metadata_batch(['p1'])
    clickhouse.get_pattern_metadata_batch.assert_called_once_with(['p1'], strict=False)


def test_metadata_batch_can_read_strictly():
    r, clickhouse = router()
    r.get_metadata_batch(['p1'], strict=True)
    clickhouse.get_pattern_metadata_batch.assert_called_once_with(['p1'], strict=True)


def test_prediction_metadata_is_read_strictly():
    from kato.searches.pattern_search import PatternSearcher

    searcher = PatternSearcher.__new__(PatternSearcher)
    metadata_router = Mock()
    metadata_router.get_metadata_batch.side_effect = StorageError(
        storage_type='clickhouse', operation='read patterns_metadata')
    searcher._get_metadata_router = lambda: metadata_router

    with pytest.raises(StorageError):
        searcher.attach_pattern_metadata([{'name': 'p1', 'emotives': {}}])
    assert metadata_router.get_metadata_batch.call_args.kwargs == {'strict': True}


# -- item 89: predictPattern keeps the error's type --------------------------


def test_single_symbol_read_failure_is_a_storage_error(monkeypatch):
    from kato.storage import connection_manager
    from kato.workers.pattern_processor import PatternProcessor

    processor = PatternProcessor.__new__(PatternProcessor)
    processor.name = 'test'
    processor.superkb = SimpleNamespace(id='kb')
    monkeypatch.setattr(connection_manager, 'get_clickhouse_client',
                        lambda: ClickHouse(fails=lambda q, p: True))
    with pytest.raises(StorageError) as exc_info:
        processor._single_symbol_candidates('alpha', settings=None)
    assert exc_info.value.context['operation'] == 'read patterns_data'


def test_single_symbol_without_a_client_is_a_storage_error(monkeypatch):
    from kato.storage import connection_manager
    from kato.workers.pattern_processor import PatternProcessor

    processor = PatternProcessor.__new__(PatternProcessor)
    processor.name = 'test'
    processor.superkb = SimpleNamespace(id='kb')
    monkeypatch.setattr(connection_manager, 'get_clickhouse_client', lambda: None)
    with pytest.raises(StorageError):
        processor._single_symbol_candidates('alpha', settings=None)


def test_predict_pattern_passes_storage_error_through():
    """The generic wrappers turned it into a bare Exception (500)."""
    from kato.workers import pattern_processor as module

    processor = module.PatternProcessor.__new__(module.PatternProcessor)
    processor.name = 'test'
    processor.kb_id = 'kb'
    refused = StorageError(storage_type='clickhouse', operation='read patterns_data')

    def select(*args, **kwargs):
        raise refused

    processor._single_symbol_candidates = select
    settings = SimpleNamespace(searcher=Mock())
    with pytest.raises(StorageError) as exc_info:
        processor._predict_pattern(['alpha'], [['alpha']], None, 100, settings)
    assert exc_info.value is refused


# -- item 90: a refused insert ------------------------------------------------


def knowledge_base(write_error=RuntimeError("INSERT privilege revoked")):
    kb = SuperKnowledgeBase.__new__(SuperKnowledgeBase)
    kb.id = 'kb'
    kb.redis_writer = Mock()
    kb.redis_writer.get_retired_pattern_ids.return_value = set()
    kb.redis_writer.client.set.return_value = True          # the new-pattern claim
    kb.metadata_router = Mock()
    kb.metadata_router.get_metadata_for_merge.return_value = {}
    kb.clickhouse_writer = Mock()
    kb.clickhouse_writer.write_pattern.side_effect = write_error
    return kb


def test_refused_insert_is_a_storage_error():
    kb = knowledge_base()
    pattern = Pattern([['alpha'], ['beta']])
    with pytest.raises(StorageError) as exc_info:
        kb.learnPattern(pattern)
    error = exc_info.value
    assert error.context['operation'] == 'insert patterns_data'
    assert error.recoverable is True


def test_refused_insert_gives_back_the_claim_and_the_buffered_row():
    kb = knowledge_base()
    pattern = Pattern([['alpha'], ['beta']])
    with pytest.raises(StorageError):
        kb.learnPattern(pattern)
    kb.redis_writer.release_new_pattern_claim.assert_called_once_with(pattern.name)
    kb.clickhouse_writer.discard_buffered.assert_called_once_with(pattern.name)
    kb.metadata_router.upsert_pattern_metadata.assert_not_called()
    kb.redis_writer.apply_learn.assert_not_called()


def test_a_relearn_writes_no_row_and_is_unaffected():
    kb = knowledge_base()
    kb.redis_writer.client.set.return_value = None          # claim lost: already learned
    assert kb.learnPattern(Pattern([['alpha'], ['beta']])) is False
    kb.clickhouse_writer.write_pattern.assert_not_called()
    assert kb.redis_writer.apply_learn.call_args.kwargs['increment_frequency'] is True


class RefusingClient:
    def __init__(self):
        self.inserts = []
        self.refuse = True

    def insert(self, table, rows, column_names=None, settings=None):
        if self.refuse:
            raise RuntimeError("INSERT privilege revoked")
        self.inserts.append([row[column_names.index('name')] for row in rows])


def test_a_failed_unbuffered_write_is_never_written_later():
    """At batch_size 1, the default, each write inserts its own row: a failed
    insert leaves nothing buffered for a later learn to send (item 122)."""
    client = RefusingClient()
    writer = ClickHouseWriter('kb', client)
    first, second = Pattern([['alpha']]), Pattern([['beta']])

    with pytest.raises(RuntimeError):
        writer.write_pattern(first)
    assert writer._write_buffer == [], "an unbuffered write keeps nothing to send later"
    assert writer.discard_buffered(first.name) == 0

    client.refuse = False
    writer.write_pattern(second)
    assert client.inserts == [[second.name]], "the failed row is not written later"


def test_discard_buffered_drops_only_that_patterns_row():
    client = RefusingClient()
    writer = ClickHouseWriter('kb', client, batch_size=2)
    first, second, third = Pattern([['alpha']]), Pattern([['beta']]), Pattern([['gamma']])

    writer.write_pattern(first)
    with pytest.raises(RuntimeError):
        writer.write_pattern(second)
    assert len(writer._write_buffer) == 2, "a failed flush keeps its rows"

    assert writer.discard_buffered(first.name) == 1
    assert len(writer._write_buffer) == 1

    client.refuse = False
    writer.write_pattern(third)
    assert client.inserts == [[second.name, third.name]], "the discarded row is not written later"


def test_discard_buffered_keeps_other_rows():
    client = RefusingClient()
    writer = ClickHouseWriter('kb', client, batch_size=5)
    first, second = Pattern([['alpha']]), Pattern([['beta']])
    writer.write_pattern(first)
    writer.write_pattern(second)
    assert writer.discard_buffered(first.name) == 1
    assert len(writer._write_buffer) == 1
    assert writer.discard_buffered('absent') == 0


def test_discard_buffered_on_an_empty_writer():
    assert ClickHouseWriter('kb', RefusingClient()).discard_buffered('x') == 0

