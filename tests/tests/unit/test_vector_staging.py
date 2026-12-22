"""Observed vectors wait in Redis for their learn, not in processor memory.

They used to wait in a list on the VectorProcessor. That processor is shared by
every session on a node, and each uvicorn worker has its own, so a vector got to
Qdrant only if the learn landed on the worker that took the observe -- and then
in whichever session learned next there. With 4 workers, 2 of 20 observed
vectors never reached Qdrant.
"""

import logging
import os
import sys
from unittest.mock import Mock

import numpy as np
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from fixtures.fake_redis import FakeRedis  # noqa: E402

from kato.config.session_config import VECTOR_EVENT_MODE_SELF_ONLY  # noqa: E402
from kato.exceptions import StorageError  # noqa: E402
from kato.representations.vector_object import VectorObject  # noqa: E402
from kato.storage.vector_staging import VectorStaging, vector_names_in  # noqa: E402
from kato.workers.vector_processor import VectorProcessor  # noqa: E402


def make_processor(redis=None, indexed=()):
    """A VectorProcessor as one uvicorn worker would hold it, over shared Redis."""
    processor = VectorProcessor.__new__(VectorProcessor)
    processor.vector_indexer = Mock()
    # A node without vectors yet: no dimension to check against (B13).
    processor.vector_indexer.expected_dimension.return_value = None
    processor.vector_indexer.findNearestPoints.return_value = []
    processor.vector_indexer.assignNewlyLearnedToWorkers.return_value = []
    processor.vector_indexer.existing_names.side_effect = (
        lambda names: {n for n in names if n in set(indexed)}
    )
    processor.vector_staging = VectorStaging(redis or FakeRedis(), 'node')
    processor.default_staging_ttl = 3600
    return processor


def observe(processor, vector, ttl=None):
    return processor.process([vector], vector_event_mode=VECTOR_EVENT_MODE_SELF_ONLY,
                             staging_ttl=ttl)


def indexed_names(processor):
    return [
        v.name
        for call in processor.vector_indexer.assignNewlyLearnedToWorkers.call_args_list
        for v in call.args[0]
    ]


def test_learn_on_another_worker_indexes_the_observed_vector():
    """The bug itself: observe on one worker, learn on another."""
    shared_redis = FakeRedis()
    worker_a = make_processor(shared_redis)
    worker_b = make_processor(shared_redis)

    symbols = observe(worker_a, [1.0, 2.0, 3.0])
    worker_b.learn_from([symbols, ['label']])

    assert indexed_names(worker_b) == symbols
    assert indexed_names(worker_a) == []
    staged = [key for key in shared_redis.data if key.startswith('node:vector_staging:')]
    assert staged == [], "indexed vector should leave staging"
    # The node's dimension, recorded by the first vector observed, stays.
    assert shared_redis.data == {'node:vector_dimension': '3'}


def test_learn_indexes_only_the_vectors_its_stm_names():
    """Another session's staged vector is not this learn's to index."""
    shared_redis = FakeRedis()
    processor = make_processor(shared_redis)

    mine = observe(processor, [1.0, 0.0, 0.0])
    theirs = observe(processor, [0.0, 1.0, 0.0])
    processor.learn_from([mine, ['label']])

    assert indexed_names(processor) == mine
    assert list(processor.vector_staging.fetch(theirs)) == theirs


def test_staging_round_trips_dtype_so_the_name_still_matches():
    """Staging round-trips the array exactly, so it decodes to the same name."""
    staging = VectorStaging(FakeRedis(), 'node')
    for array in (np.array([1, 0, 0, 0]), np.array([0.1, 0.2, 0.3]),
                  np.array([1.5, -2.25], dtype=np.float32)):
        vector = VectorObject(array)
        staging.stage(vector, 60)
        restored = staging.fetch([vector.name])[vector.name]
        assert restored.name == vector.name
        assert restored.vector.dtype == array.dtype
        assert np.array_equal(restored.vector, array)


def test_a_vector_that_fails_to_index_stops_the_learn_and_stays_staged():
    """Item 126: a 503 the caller can retry, not a learn that loses the vector."""
    processor = make_processor()
    symbols = observe(processor, [1.0, 2.0, 3.0])
    processor.vector_indexer.assignNewlyLearnedToWorkers.return_value = symbols

    with pytest.raises(StorageError) as refused:
        processor.learn_from([symbols, ['label']])

    assert refused.value.context['storage_type'] == 'qdrant'
    assert list(processor.vector_staging.fetch(symbols)) == symbols


def test_an_indexer_that_raises_stops_the_learn_and_keeps_the_vectors_staged():
    processor = make_processor()
    symbols = observe(processor, [1.0, 2.0, 3.0])
    processor.vector_indexer.assignNewlyLearnedToWorkers.side_effect = ConnectionError("Qdrant is down")

    with pytest.raises(StorageError):
        processor.learn_from([symbols, ['label']])

    assert list(processor.vector_staging.fetch(symbols)) == symbols


def test_a_failed_existence_check_stops_the_learn():
    processor = make_processor()
    processor.vector_indexer.existing_names.side_effect = ConnectionError("Qdrant is down")

    with pytest.raises(StorageError) as refused:
        processor.learn_from([['VCTR|' + 'c' * 40], ['label']])

    assert refused.value.context['operation'] == 'check_vectors'


def test_observe_extends_the_staged_vectors_of_the_stm():
    """A sequence observed for longer than the TTL keeps its first vectors."""
    redis = FakeRedis()
    processor = make_processor(redis)
    first = observe(processor, [1.0, 2.0, 3.0], ttl=600)
    key = f"node:vector_staging:{first[0]}"
    redis.ttl[key] = 5  # nearly expired

    processor.refresh_staged([first, ['later-event']], ttl_seconds=600)

    assert redis.ttl[key] == 600


def test_a_vector_lost_before_its_learn_is_logged_not_silent(caplog):
    processor = make_processor(indexed={'VCTR|' + 'b' * 40})
    lost = 'VCTR|' + 'a' * 40
    neighbour = 'VCTR|' + 'b' * 40

    with caplog.at_level(logging.ERROR, logger='kato.vector_processor'):
        processor.learn_from([[lost, neighbour], ['label']])

    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and lost in errors[0] and neighbour not in errors[0]


def test_vector_names_in_dedupes_and_ignores_strings():
    stm = [['VCTR|x', 'a'], ['VCTR|y', 'VCTR|x'], ['b']]
    assert vector_names_in(stm) == ['VCTR|x', 'VCTR|y']



def test_vector_names_are_exact_and_independent_of_input_type():
    """Names hash the exact float64 values and shape (B10)."""
    long_a = np.zeros(1536)
    long_b = long_a.copy()
    long_b[700] = 1.0
    assert VectorObject(long_a).name != VectorObject(long_b).name   # str() abbreviates past 1000 values
    tiny = np.array([0.1, 0.2])
    assert VectorObject(tiny).name != VectorObject(tiny + 1e-10).name  # str() keeps 8 digits
    assert VectorObject(np.array([1, 0])).name == VectorObject(np.array([1.0, 0.0])).name
    assert VectorObject(tiny) == VectorObject(tiny.copy())
    assert hash(VectorObject(tiny)) == hash(VectorObject(tiny.copy()))
