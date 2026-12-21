"""Backlog item 100 (DECISION-093): retirements are recorded in ClickHouse first.

Retire, un-retire and a purge's last step write kato.retired_patterns before
Redis, so a change the caller is told succeeded survives a Redis loss; a
ClickHouse failure stops the change before Redis is touched. Tombstones only
Redis held are copied to ClickHouse when a node is first opened. The live test
(tests/tests/live/test_retirements_durable_100.py) proves it on real stores.
"""

from unittest.mock import Mock, call

import pytest

from kato.exceptions import StorageError
from kato.informatics.knowledge_base import SuperKnowledgeBase
from kato.workers.pattern_processor import PatternProcessor

A, B, C = "a" * 40, "b" * 40, "c" * 40
REFUSED = StorageError(storage_type="clickhouse", operation="record", resource_id="kb", message="refused")


def processor(durable=None):
    pp = PatternProcessor.__new__(PatternProcessor)
    pp.superkb = Mock()
    order = Mock()
    pp.superkb.clickhouse_writer = order.clickhouse
    pp.superkb.redis_writer = order.redis
    order.clickhouse.get_retirements.return_value = durable or {}
    order.redis.get_retirement_records.return_value = {}
    return pp, order


def test_retire_records_in_clickhouse_before_redis():
    pp, order = processor(durable={B: 'purged'})
    pp.retire_patterns([A, B, f"PTRN|{A}"])
    assert order.mock_calls == [
        call.clickhouse.get_retirements([A, B]),
        call.clickhouse.record_retirements([A], 'retired'),
        call.redis.retire_patterns([A, B], states={B: 'purged'}),
    ]


def test_a_retire_clickhouse_refuses_leaves_redis_alone():
    pp, order = processor()
    order.clickhouse.record_retirements.side_effect = REFUSED
    with pytest.raises(StorageError):
        pp.retire_patterns([A])
    order.redis.retire_patterns.assert_not_called()


def test_un_retire_records_active_in_clickhouse_before_redis():
    pp, order = processor(durable={A: 'retired'})
    order.redis.get_retirement_records.return_value = {B: {'state': 'retired'}}
    pp.un_retire_patterns([A, B, C])
    assert order.mock_calls[-2:] == [
        call.clickhouse.record_retirements([A, B], 'active'),
        call.redis.un_retire_patterns([A, B, C]),
    ]


def test_a_purge_records_purged_before_redis_marks_it():
    pp, order = processor()
    pp._mark_purged([A, B])
    assert order.mock_calls == [
        call.clickhouse.record_retirements([A, B], 'purged'),
        call.redis.mark_pattern_purged(A),
        call.redis.mark_pattern_purged(B),
    ]


def test_a_purge_clickhouse_refuses_is_left_for_the_next_call():
    pp, order = processor()
    order.clickhouse.record_retirements.side_effect = REFUSED
    with pytest.raises(StorageError):
        pp._mark_purged([A])
    order.redis.mark_pattern_purged.assert_not_called()


def knowledge_base(redis_records: dict, recorded: dict):
    kb = SuperKnowledgeBase.__new__(SuperKnowledgeBase)
    kb.id = 'kb'
    kb.redis_writer = Mock()
    kb.redis_writer.get_retired_pattern_ids.return_value = set(redis_records)
    kb.redis_writer.get_retirement_records.side_effect = lambda names: {
        n: redis_records[n] for n in names if n in redis_records}
    kb.clickhouse_writer = Mock()
    kb.clickhouse_writer.get_retirements.return_value = recorded
    return kb


def test_opening_a_node_copies_tombstones_only_redis_holds():
    kb = knowledge_base(
        redis_records={A: {'state': 'retired'}, B: {'state': 'purged'}, C: {'state': 'prepared'},
                       'not-a-sha1': {'state': 'retired'}},
        recorded={A: 'retired'})
    kb._copy_retirements_to_clickhouse()

    kwargs = kb.clickhouse_writer.get_retirements.call_args
    assert kwargs.kwargs == {'include_active': True}, "an un-retired name is not copied back"
    written = {c.args[1]: sorted(c.args[0]) for c in kb.clickhouse_writer.record_retirements.call_args_list}
    assert written == {'retired': [C], 'purged': [B]}
    versions = {c.kwargs['version'] for c in kb.clickhouse_writer.record_retirements.call_args_list}
    assert len(versions) == 1, "one version, taken before Redis was read"


def test_a_node_with_no_tombstones_reads_nothing_more():
    kb = knowledge_base(redis_records={}, recorded={})
    kb._copy_retirements_to_clickhouse()
    kb.clickhouse_writer.get_retirements.assert_not_called()


def test_a_failed_copy_does_not_stop_the_node_opening():
    kb = knowledge_base(redis_records={A: {'state': 'retired'}}, recorded={})
    kb.clickhouse_writer.get_retirements.side_effect = REFUSED
    kb._copy_retirements_to_clickhouse()  # logged, not raised
