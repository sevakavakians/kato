"""Backlog item 106 (DECISION-074): store failures on GET /pattern and on the
prediction path's Redis reads are a 503.

GET /pattern answered 404 "not found" when ClickHouse could not read the pattern,
200 without emotives when it could not read its metadata, 200 with frequency 0
when Redis could not read the frequency, and 500 when Redis could not read the
retirement records. On the prediction path a failed frequency read returned 0s,
counted as "learned once", so every candidate was scored with frequency 1; the
global counters read as zeros; the symbol table and retirement reads raised
plain errors (500).
"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kato.exceptions import StorageError
from kato.informatics.knowledge_base import SuperKnowledgeBase
from kato.storage.clickhouse_writer import ClickHouseWriter
from kato.storage.metadata_router import MetadataRouter
from kato.storage.redis_writer import RedisWriter


class Down:
    """A client whose every call fails, as a store that cannot answer."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise ConnectionError(f"{name}: store unavailable")
        return fail


def redis_writer():
    return RedisWriter('kb', Down())


# -- the reads --------------------------------------------------------------

def test_pattern_row_read_is_lenient_by_default():
    assert ClickHouseWriter('kb', Down()).get_pattern_data('p1') is None


def test_pattern_row_read_can_raise():
    with pytest.raises(StorageError) as exc_info:
        ClickHouseWriter('kb', Down()).get_pattern_data('p1', strict=True)
    assert exc_info.value.context['storage_type'] == 'clickhouse'
    assert exc_info.value.context['operation'] == 'read patterns_data'


def test_frequency_read_is_lenient_by_default():
    assert redis_writer().get_frequency_batch(['p1', 'p2']) == {'p1': 0, 'p2': 0}


def test_frequency_read_can_raise():
    with pytest.raises(StorageError) as exc_info:
        redis_writer().get_frequency_batch(['p1'], strict=True)
    assert exc_info.value.context['storage_type'] == 'redis'
    assert exc_info.value.context['operation'] == 'read pattern frequencies'


@pytest.mark.parametrize('read', [
    lambda w: w.get_retirement_records(['p1']),
    lambda w: w.get_retired_pattern_ids(['p1']),
    lambda w: w.get_retired_pattern_ids(),
], ids=['records', 'ids-of-names', 'all-ids'])
def test_retirement_reads_raise_storage_error(read):
    with pytest.raises(StorageError) as exc_info:
        read(redis_writer())
    assert exc_info.value.context['operation'] == 'read retired patterns'


def test_symbol_table_read_raises_storage_error():
    with pytest.raises(StorageError) as exc_info:
        redis_writer().get_all_symbols_batch()
    assert exc_info.value.context['operation'] == 'read symbol statistics'


def test_metadata_read_passes_strict_to_both_stores():
    clickhouse, redis = Mock(), Mock()
    clickhouse.get_pattern_metadata_batch.return_value = {}
    redis.get_frequency_batch.return_value = {}
    router = MetadataRouter('kb', redis, clickhouse)

    router.get_metadata('p1', strict=True)
    clickhouse.get_pattern_metadata_batch.assert_called_once_with(['p1'], strict=True)
    redis.get_frequency_batch.assert_called_once_with(['p1'], strict=True)


def test_metadata_read_stays_lenient_by_default():
    clickhouse, redis = Mock(), Mock()
    clickhouse.get_pattern_metadata_batch.return_value = {}
    redis.get_frequency_batch.return_value = {}
    MetadataRouter('kb', redis, clickhouse).get_metadata('p1')
    clickhouse.get_pattern_metadata_batch.assert_called_once_with(['p1'], strict=False)
    redis.get_frequency_batch.assert_called_once_with(['p1'], strict=False)


# -- GET /pattern ------------------------------------------------------------

def knowledge_base():
    kb = SuperKnowledgeBase.__new__(SuperKnowledgeBase)
    kb.id = 'kb'
    kb.redis_writer = Mock()
    kb.redis_writer.get_global_metadata.return_value = {'stats_version': 0}
    kb.clickhouse_writer = Mock()
    kb.clickhouse_writer.get_pattern_data.return_value = {
        'pattern_data': [['a'], ['b']], 'length': 2, 'name': 'p1'}
    kb.metadata_router = Mock()
    kb.metadata_router.get_metadata.return_value = {'frequency': 3, 'emotives': [{'joy': 1.0}]}
    return kb


def test_get_pattern_reads_both_stores_strictly():
    kb = knowledge_base()
    assert kb.getPattern('p1')['frequency'] == 3
    kb.clickhouse_writer.get_pattern_data.assert_called_once_with('p1', strict=True)
    kb.metadata_router.get_metadata.assert_called_once_with('p1', strict=True)


@pytest.mark.parametrize('failing', ['pattern', 'metadata'])
def test_get_pattern_passes_storage_error_through(failing):
    kb = knowledge_base()
    refused = StorageError(storage_type='clickhouse', operation='read')
    if failing == 'pattern':
        kb.clickhouse_writer.get_pattern_data.side_effect = refused
    else:
        kb.metadata_router.get_metadata.side_effect = refused
    with pytest.raises(StorageError) as exc_info:
        kb.getPattern('p1')
    assert exc_info.value is refused


def test_a_missing_pattern_is_still_none():
    kb = knowledge_base()
    kb.clickhouse_writer.get_pattern_data.return_value = None
    assert kb.getPattern('p1') is None


def test_pattern_operations_passes_storage_error_through():
    from kato.workers.pattern_operations import PatternOperations

    ops = PatternOperations.__new__(PatternOperations)
    refused = StorageError(storage_type='redis', operation='read retired patterns')
    superkb = Mock()
    superkb.getPattern.return_value = {'name': 'p1', 'pattern_data': [['a']]}
    superkb.redis_writer.get_retired_pattern_ids.side_effect = refused
    ops.pattern_processor = SimpleNamespace(superkb=superkb)
    with pytest.raises(StorageError) as exc_info:
        ops.get_pattern('PTRN|p1')
    assert exc_info.value is refused


# -- the prediction path -------------------------------------------------------

def test_prediction_frequencies_are_read_strictly():
    from kato.workers.pattern_processor import PatternProcessor

    processor = PatternProcessor.__new__(PatternProcessor)
    processor.kb_id = 'kb'
    processor.superkb = SimpleNamespace(redis_writer=redis_writer())
    with pytest.raises(StorageError):
        processor._attach_frequencies([{'name': 'p1'}])
