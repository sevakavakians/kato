"""clear-all and purge must remove vectors from Qdrant, and say so when they cannot.

The end-to-end behaviour is covered against a live stack in
tests/integration/test_vector_qdrant_storage.py and
tests/api/test_pattern_purge_endpoints.py. These pin the failure paths, which a
live Qdrant does not produce on demand: a failed delete must never let clear-all
report success or let purge mark a pattern 'purged' while its vector survives.
"""

import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..')))

from kato.workers.pattern_processor import PatternProcessor  # noqa: E402
from kato.workers.vector_processor import VectorProcessor  # noqa: E402

SHARED = 'VCTR|' + '1' * 40
PRIVATE = 'VCTR|' + '2' * 40


class FakeRedis:
    """Just what _delete_orphaned_vectors reads: tombstone snapshots and references."""

    def __init__(self, snapshots, still_referenced=()):
        self.snapshots = snapshots
        self.still_referenced = set(still_referenced)

    @staticmethod
    def normalize_pattern_name(name):
        return name.removeprefix('PTRN|')

    def get_retirement_records(self, names):
        return {
            name: {'state': 'redis_cleaned', 'snapshot': {'symbol_counts': self.snapshots[name]}}
            for name in names if name in self.snapshots
        }

    def symbols_without_patterns(self, symbols):
        return [s for s in symbols if s not in self.still_referenced]


class FakeIndexer:
    def __init__(self, fail=()):
        self.fail = set(fail)
        self.deleted = []

    def delete_vectors(self, names):
        self.deleted.extend(n for n in names if n not in self.fail)
        return [n for n in names if n in self.fail]


def _processor(redis):
    processor = object.__new__(PatternProcessor)
    processor.superkb = SimpleNamespace(redis_writer=redis)
    return processor


def test_only_unreferenced_vectors_are_deleted():
    redis = FakeRedis(
        {'p1': {SHARED: 1, PRIVATE: 1, 'plain': 1}},
        still_referenced={SHARED},
    )
    indexer = FakeIndexer()

    settled, failed = _processor(redis)._delete_orphaned_vectors(['p1'], indexer)

    assert settled == ['p1'] and failed == {}
    assert indexer.deleted == [PRIVATE]


def test_failed_vector_delete_keeps_the_pattern_unmarked():
    """The pattern goes to 'failed' so the next purge call retries it."""
    redis = FakeRedis({'p1': {PRIVATE: 1}, 'p2': {'plain': 2}})
    indexer = FakeIndexer(fail={PRIVATE})

    settled, failed = _processor(redis)._delete_orphaned_vectors(['p1', 'p2'], indexer)

    assert settled == ['p2']
    assert 'vector deletion failed' in failed['p1']


def test_indexer_exception_is_reported_per_pattern_not_raised():
    class Exploding:
        def delete_vectors(self, names):
            raise ConnectionError('qdrant down')

    redis = FakeRedis({'p1': {PRIVATE: 1}})
    settled, failed = _processor(redis)._delete_orphaned_vectors(['p1'], Exploding())

    assert settled == [] and 'p1' in failed


def test_patterns_without_vectors_skip_qdrant():
    class MustNotBeCalled:
        def delete_vectors(self, names):
            raise AssertionError('no vectors to delete')

    redis = FakeRedis({'p1': {'a': 1, 'b': 1}})
    settled, failed = _processor(redis)._delete_orphaned_vectors(['p1'], MustNotBeCalled())

    assert settled == ['p1'] and failed == {}


def test_clear_all_propagates_a_qdrant_failure():
    """clear-all must not report success while the vectors are still there."""
    processor = object.__new__(VectorProcessor)
    processor.indexer_type = 'VI'

    class FailingIndexer:
        def clear_all_vectors(self):
            raise RuntimeError('qdrant down')

        def clearPatternsFromRAM(self):
            pass

    processor.vector_indexer = FailingIndexer()
    with pytest.raises(RuntimeError):
        processor.clear_all_memory()
