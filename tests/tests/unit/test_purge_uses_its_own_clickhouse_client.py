"""
The purge's worker-thread steps read ClickHouse only through the purge's own client.

clickhouse-connect clients are session-bound: a query on one while another
thread has a query in flight on it raises "Attempt to execute concurrent
queries within the same session". The node's shared client is used from the
event loop thread, so the purge, whose per-pattern steps run in
asyncio.to_thread, builds a dedicated client and passes it down.

One read escaped that client. A pattern with no affinity ledger (a legacy
pattern, or any pattern learned without emotives, since an empty contribution
writes no ledger) had its emotives read through superkb.metadata_router, which
is backed by the shared client. Under concurrent load that failed unrelated
requests with a 500 (new-node processor start-up, observe, predictions), and
on the purge side the read's error handling returned {}, so a legacy
pattern's affinity contribution was silently not reversed.
"""

import os
import sys
import threading
from unittest.mock import Mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from kato.workers.pattern_processor import PatternProcessor


def _shared_client_guard():
    """A stand-in for superkb's shared stores that fails if a worker touches them."""
    touched = []

    def refuse(*args, **kwargs):
        touched.append(threading.current_thread().name)
        raise AssertionError('the shared ClickHouse client was used from a purge step')

    guard = Mock()
    guard.get_metadata_for_merge.side_effect = refuse
    guard.get_pattern_metadata_batch.side_effect = refuse
    guard.get_pattern_data.side_effect = refuse
    return guard, touched


def _processor(ledger=None, frequency=1, persistence=5):
    processor = object.__new__(PatternProcessor)
    processor.kb_id = 'kb_test'

    redis_writer = Mock()
    redis_writer.get_affinity_ledger.return_value = ledger
    redis_writer.get_frequency.return_value = frequency
    redis_writer.get_retirement_records.return_value = {'abc': {'state': 'retired'}}
    redis_writer.build_purge_snapshot.side_effect = (
        lambda name, symbol_counts, affinity: {
            'had_pattern_record': True, 'affinity': affinity})
    redis_writer.prepare_pattern_purge.return_value = 'prepared'
    redis_writer.purge_pattern_records.return_value = 'redis_cleaned'

    metadata_router, router_touched = _shared_client_guard()
    shared_writer, writer_touched = _shared_client_guard()

    processor.superkb = Mock()
    processor.superkb.redis_writer = redis_writer
    processor.superkb.metadata_router = metadata_router
    processor.superkb.clickhouse_writer = shared_writer
    processor.superkb.persistence = persistence
    processor.superkb.node_max_persistence.return_value = persistence
    return processor, redis_writer, router_touched + writer_touched


def _purge_writer(emotives):
    writer = Mock()
    writer.get_pattern_metadata_batch.return_value = (
        {'abc': {'emotives': emotives}} if emotives is not None else {})
    writer.get_pattern_data.return_value = {'pattern_data': [['a', 'b'], ['c']]}
    return writer


def test_without_a_ledger_emotives_are_read_through_the_passed_client():
    processor, _, touched = _processor(ledger=None)
    writer = _purge_writer([{'joy': 0.4}, {'joy': 0.8}])

    contribution = processor._resolve_affinity_contribution('abc', writer)

    # strict: a failed read must not be taken as "no emotives" (B2).
    writer.get_pattern_metadata_batch.assert_called_once_with(['abc'], strict=True)
    # Learned once, both emotives inside the persistence window: exact.
    assert contribution.keys() == {'joy'}
    assert abs(contribution['joy'] - 0.6) < 1e-9
    assert touched == []


def test_with_a_ledger_no_clickhouse_read_is_made():
    processor, _, touched = _processor(ledger={'joy': 0.25})
    writer = _purge_writer([{'joy': 0.9}])

    assert processor._resolve_affinity_contribution('abc', writer) == {'joy': 0.25}
    writer.get_pattern_metadata_batch.assert_not_called()
    assert touched == []


def test_a_pattern_without_emotives_contributes_nothing():
    processor, _, touched = _processor(ledger=None)
    writer = _purge_writer(None)

    assert processor._resolve_affinity_contribution('abc', writer) == {}
    assert touched == []


def test_the_per_pattern_purge_step_in_a_worker_thread_stays_off_the_shared_client():
    """The step as the purge runs it: in a worker thread, with no ledger."""
    processor, redis_writer, touched = _processor(ledger=None)
    writer = _purge_writer([{'joy': 0.5}])
    errors = []

    def run():
        try:
            processor._purge_one_from_redis('abc', writer)
        except Exception as e:  # surfaced below, on the test thread
            errors.append(e)

    worker = threading.Thread(target=run, name='purge-worker')
    worker.start()
    worker.join()

    assert errors == []
    assert touched == []
    snapshot = redis_writer.prepare_pattern_purge.call_args.args[1]
    assert snapshot['affinity'] == {'joy': 0.5}
    redis_writer.purge_pattern_records.assert_called_once_with('abc')
