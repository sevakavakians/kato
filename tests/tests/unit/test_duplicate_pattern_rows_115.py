"""Backlog item 115 (DECISION-087): a learn writes no second row of a stored pattern.

A learn takes a pattern for new when Redis has no frequency key for it. Redis
can lose that key (a Redis loss, an eviction) while ClickHouse keeps the
pattern's patterns_data row, and patterns_data is a plain MergeTree: the next
learn wrote a second, identical row, which GET /patterns/count and
finalize-training counted as a second pattern. The learn now looks first, and
the check is strict: a failed check must not read as "absent".

The behaviour on real stores is proven by tests/tests/live/test_duplicate_pattern_rows_115.py.
"""

from unittest.mock import Mock

import pytest

from kato.exceptions import StorageError
from kato.informatics.knowledge_base import SuperKnowledgeBase
from kato.representations.pattern import Pattern
from kato.storage.clickhouse_writer import ClickHouseWriter

STORED_META = {'name': 'stored', 'emotives': [], 'metadata': {}}


def knowledge_base(stored, meta=STORED_META):
    """Redis says the pattern is new. `meta` is its patterns_metadata row ({}:
    none), `stored` what the patterns_data check answers (or raises)."""
    kb = SuperKnowledgeBase.__new__(SuperKnowledgeBase)
    kb.id = 'kb'
    kb.redis_writer = Mock()
    kb.redis_writer.get_retired_pattern_ids.return_value = set()
    kb.redis_writer.client.set.return_value = True          # Redis: a new pattern
    kb.metadata_router = Mock()
    kb.metadata_router.get_metadata_for_merge.return_value = meta
    kb.clickhouse_writer = Mock()
    if isinstance(stored, Exception):
        kb.clickhouse_writer.pattern_exists.side_effect = stored
    else:
        kb.clickhouse_writer.pattern_exists.return_value = stored
    kb.node_max_persistence = Mock(return_value=5)
    kb._update_symbol_affinity = Mock()
    return kb


def test_a_pattern_clickhouse_already_holds_gets_no_second_row():
    kb = knowledge_base(stored=True)
    pattern = Pattern([['alpha'], ['beta']])
    assert kb.learnPattern(pattern) is True, "Redis had not counted it: new to Redis"
    kb.clickhouse_writer.pattern_exists.assert_called_once_with(
        pattern.name, pattern.length, strict=True)
    kb.clickhouse_writer.write_pattern.assert_not_called()
    # The Redis side is counted as for a new pattern: Redis had lost it.
    stats = kb.redis_writer.batch_update_symbol_stats.call_args.kwargs
    assert stats['is_new_pattern'] is True
    kb.metadata_router.upsert_pattern_metadata.assert_called_once()


def test_a_new_pattern_is_written_without_a_lookup():
    # No metadata row: new to ClickHouse too. The common case pays nothing.
    kb = knowledge_base(stored=False, meta={})
    pattern = Pattern([['alpha'], ['beta']])
    assert kb.learnPattern(pattern) is True
    kb.clickhouse_writer.pattern_exists.assert_not_called()
    kb.clickhouse_writer.write_pattern.assert_called_once_with(pattern)


def test_a_metadata_row_without_a_pattern_row_writes_the_row():
    kb = knowledge_base(stored=False)
    pattern = Pattern([['alpha'], ['beta']])
    assert kb.learnPattern(pattern) is True
    kb.clickhouse_writer.pattern_exists.assert_called_once_with(
        pattern.name, pattern.length, strict=True)
    kb.clickhouse_writer.write_pattern.assert_called_once_with(pattern)


def test_a_failed_check_writes_nothing_and_gives_back_the_claim():
    refused = StorageError(storage_type="clickhouse", operation="read patterns_data",
                           resource_id='kb', message="SELECT privilege revoked")
    kb = knowledge_base(stored=refused)
    pattern = Pattern([['alpha'], ['beta']])
    with pytest.raises(StorageError) as exc_info:
        kb.learnPattern(pattern)
    assert exc_info.value is refused
    kb.redis_writer.release_new_pattern_claim.assert_called_once_with(pattern.name)
    kb.clickhouse_writer.write_pattern.assert_not_called()
    kb.metadata_router.upsert_pattern_metadata.assert_not_called()
    kb.redis_writer.batch_update_symbol_stats.assert_not_called()


def test_a_relearn_does_not_look():
    kb = knowledge_base(stored=False)
    kb.redis_writer.client.set.return_value = None          # Redis: already learned
    assert kb.learnPattern(Pattern([['alpha'], ['beta']])) is False
    kb.clickhouse_writer.pattern_exists.assert_not_called()
    kb.clickhouse_writer.write_pattern.assert_not_called()


# -- ClickHouseWriter.pattern_exists -----------------------------------------


class Down:
    """A client whose every call fails, as a store that cannot answer."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise ConnectionError(f"{name}: store unavailable")
        return fail


class Recording:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def query(self, sql, parameters=None):
        self.calls.append((sql, parameters))
        return Mock(result_rows=self.rows)


def test_pattern_exists_is_lenient_by_default():
    assert ClickHouseWriter('kb', Down()).pattern_exists('a' * 40) is False


def test_pattern_exists_can_raise():
    with pytest.raises(StorageError) as exc_info:
        ClickHouseWriter('kb', Down()).pattern_exists('a' * 40, 2, strict=True)
    assert exc_info.value.context['storage_type'] == 'clickhouse'
    assert exc_info.value.context['operation'] == 'read patterns_data'


@pytest.mark.parametrize('rows, expected', [([(1,)], True), ([], False)])
def test_pattern_exists_with_a_length_binds_the_whole_sorting_key(rows, expected):
    client = Recording(rows)
    assert ClickHouseWriter('kb', client).pattern_exists('a' * 40, 2) is expected
    sql, parameters = client.calls[0]
    assert parameters == {'kb_id': 'kb', 'length': 2, 'name': 'a' * 40}
    assert 'length = %(length)s' in sql
