"""Backlog item 107 (DECISION-075): the kato_ops read endpoints answer 503 when
a store cannot answer.

GET /symbols/stats answered 500 (its catch-all swallowed the StorageError).
GET /symbols/affinity and /symbols/{symbol}/affinity answered 200 with empty
affinity, because the reads returned {} on a Redis failure. GET /patterns/count
answered 200 with 0, because the count returned 0 on a ClickHouse failure.
"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kato.exceptions import StorageError
from kato.storage.clickhouse_writer import ClickHouseWriter
from kato.storage.redis_writer import RedisWriter
from kato.workers.pattern_operations import PatternOperations


class Down:
    """A client whose every call fails, as a store that cannot answer."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise ConnectionError(f"{name}: store unavailable")
        return fail


@pytest.mark.parametrize('read', [
    lambda w, **k: w.get_symbol_affinity('alpha', **k),
    lambda w, **k: w.get_all_symbol_affinities(**k),
], ids=['one-symbol', 'all-symbols'])
def test_affinity_reads_are_lenient_by_default(read):
    assert read(RedisWriter('kb', Down())) == {}


@pytest.mark.parametrize('read', [
    lambda w, **k: w.get_symbol_affinity('alpha', **k),
    lambda w, **k: w.get_all_symbol_affinities(**k),
], ids=['one-symbol', 'all-symbols'])
def test_affinity_reads_can_raise(read):
    with pytest.raises(StorageError) as exc_info:
        read(RedisWriter('kb', Down()), strict=True)
    assert exc_info.value.context['storage_type'] == 'redis'
    assert exc_info.value.context['operation'] == 'read symbol affinity'


def test_pattern_count_is_lenient_by_default():
    assert ClickHouseWriter('kb', Down()).count_patterns() == 0


def test_pattern_count_can_raise():
    with pytest.raises(StorageError) as exc_info:
        ClickHouseWriter('kb', Down()).count_patterns(strict=True)
    assert exc_info.value.context['storage_type'] == 'clickhouse'
    assert exc_info.value.context['operation'] == 'count patterns_data'


def operations(writer):
    ops = PatternOperations.__new__(PatternOperations)
    ops.pattern_processor = SimpleNamespace(superkb=SimpleNamespace(id='kb', clickhouse_writer=writer))
    return ops


def test_get_pattern_count_counts_strictly():
    writer = Mock()
    writer.count_patterns.return_value = 7
    assert operations(writer).get_pattern_count(flush=True) == 7
    writer.count_patterns.assert_called_once_with(strict=True)


def test_get_pattern_count_passes_storage_error_through():
    writer = Mock()
    refused = StorageError(storage_type='clickhouse', operation='count patterns_data')
    writer.count_patterns.side_effect = refused
    with pytest.raises(StorageError) as exc_info:
        operations(writer).get_pattern_count(flush=False)
    assert exc_info.value is refused


def test_a_failed_flush_is_a_storage_error_not_a_zero():
    writer = Mock()
    writer.flush_if_pending.side_effect = RuntimeError("INSERT refused")
    with pytest.raises(StorageError) as exc_info:
        operations(writer).get_pattern_count(flush=True)
    assert exc_info.value.context['operation'] == 'count patterns_data'
    writer.count_patterns.assert_not_called()
