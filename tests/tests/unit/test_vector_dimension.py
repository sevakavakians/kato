"""Backlog items 84 and 85 (DECISION-072): a node's vector dimension.

84: an empty vector, or one of more than 65,536 dimensions (Qdrant's limit), was
accepted, never stored, and then locked the node to a dimension it could not
use. Now the observe request refuses it (422, with the request's other fields),
and the vector processor refuses it for direct callers.

85: the node's dimension was known only once its first learn created the Qdrant
collection, so before that a vector of a second dimension was accepted and then
never stored. Now the first vector observed on a node records the dimension in
Redis, shared by every worker, and a vector of another dimension is refused at
observe (400), as it is once the collection exists.
"""

import os
import sys
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from fixtures.fake_redis import FakeRedis  # noqa: E402

from kato.api.schemas.observation import (  # noqa: E402
    ObservationData,
    ObservationSequenceRequest,
)
from kato.config.session_config import (  # noqa: E402
    MAX_VECTOR_DIMENSION,
    VECTOR_EVENT_MODE_SELF_ONLY,
)
from kato.exceptions import VectorDimensionError  # noqa: E402
from kato.storage.vector_staging import VectorStaging  # noqa: E402
from kato.workers.vector_processor import VectorProcessor  # noqa: E402

DIMENSION_KEY = 'node:vector_dimension'


def make_processor(redis=None, collection_dimension=None):
    """A VectorProcessor as one uvicorn worker holds it, over shared Redis."""
    processor = VectorProcessor.__new__(VectorProcessor)
    processor.indexer_type = 'VI'
    processor.vector_indexer = Mock()
    processor.vector_indexer.expected_dimension.return_value = collection_dimension
    processor.vector_indexer.findNearestPoints.return_value = []
    processor.vector_staging = VectorStaging(redis if redis is not None else FakeRedis(), 'node')
    processor.default_staging_ttl = 3600
    return processor


def observe(processor, *vectors):
    return processor.process(list(vectors), vector_event_mode=VECTOR_EVENT_MODE_SELF_ONLY)


def staged(redis):
    return [key for key in redis.data if key.startswith('node:vector_staging:')]


# -- item 84: the request refuses a vector Qdrant cannot store -----------------

def test_max_vector_dimension_is_qdrants_limit():
    assert MAX_VECTOR_DIMENSION == 65536


@pytest.mark.parametrize('size', [1, 4, MAX_VECTOR_DIMENSION])
def test_request_accepts_a_vector_of_1_to_65536_dimensions(size):
    assert len(ObservationData(vectors=[[0.5] * size]).vectors[0]) == size


@pytest.mark.parametrize('size', [0, MAX_VECTOR_DIMENSION + 1])
def test_request_refuses_an_empty_or_oversized_vector(size):
    with pytest.raises(ValidationError) as exc_info:
        ObservationData(vectors=[[0.5] * 4, [0.5] * size])
    (error,) = exc_info.value.errors()
    assert error['loc'] == ('vectors', 1)


def test_request_still_allows_no_vectors():
    assert ObservationData(strings=['a']).vectors == []
    assert ObservationData(strings=['a'], vectors=[]).vectors == []


def test_sequence_request_with_an_empty_vector_is_refused_whole():
    with pytest.raises(ValidationError) as exc_info:
        ObservationSequenceRequest(observations=[
            {'strings': ['a'], 'vectors': [[1.0, 2.0]]},
            {'strings': ['b'], 'vectors': [[]]},
        ])
    (error,) = exc_info.value.errors()
    assert error['loc'] == ('observations', 1, 'vectors', 0)


@pytest.mark.parametrize('size', [0, MAX_VECTOR_DIMENSION + 1])
def test_processor_refuses_an_empty_or_oversized_vector_before_recording(size):
    redis = FakeRedis()
    processor = make_processor(redis)
    with pytest.raises(VectorDimensionError) as exc_info:
        observe(processor, [0.5] * size)
    assert exc_info.value.context['actual_dimension'] == size
    assert redis.data == {}, "nothing recorded or staged"
    # The node is still free: its first usable vector sets the dimension.
    observe(processor, [1.0, 0.0, 0.0, 0.0])
    assert redis.data[DIMENSION_KEY] == '4'


# -- item 85: the first vector observed sets the node's dimension --------------

def test_first_vector_records_the_node_dimension():
    redis = FakeRedis()
    observe(make_processor(redis), [1.0, 0.0, 0.0, 0.0])
    assert redis.data[DIMENSION_KEY] == '4'
    assert DIMENSION_KEY not in redis.ttl, "the record does not expire"


def test_vector_of_a_second_dimension_is_refused_before_the_first_learn():
    redis = FakeRedis()
    processor = make_processor(redis)
    observe(processor, [1.0, 0.0, 0.0, 0.0])

    with pytest.raises(VectorDimensionError) as exc_info:
        observe(processor, [0.1] * 10)

    assert exc_info.value.context['expected_dimension'] == 4
    assert exc_info.value.context['actual_dimension'] == 10
    assert len(staged(redis)) == 1, "the refused vector is not staged"
    assert redis.data[DIMENSION_KEY] == '4'


def test_the_same_dimension_keeps_being_accepted():
    redis = FakeRedis()
    processor = make_processor(redis)
    for i in range(5):
        observe(processor, [float(i), 1.0, 0.0, 0.0])
    assert len(staged(redis)) == 5
    assert redis.data[DIMENSION_KEY] == '4'


def test_another_worker_sees_the_recorded_dimension():
    redis = FakeRedis()
    observe(make_processor(redis), [1.0, 0.0, 0.0, 0.0])

    with pytest.raises(VectorDimensionError) as exc_info:
        observe(make_processor(redis), [0.1] * 10)
    assert exc_info.value.context['expected_dimension'] == 4


def test_the_collection_dimension_comes_first():
    """Once the first learn has created the collection, it is the node's dimension."""
    redis = FakeRedis()
    processor = make_processor(redis, collection_dimension=8)

    observe(processor, [0.5] * 8)
    with pytest.raises(VectorDimensionError) as exc_info:
        observe(processor, [0.5] * 4)

    assert exc_info.value.context['expected_dimension'] == 8
    assert DIMENSION_KEY not in redis.data, "no record needed once the collection exists"


class LostRace(FakeRedis):
    """Another worker records `winner` between this worker's read and its write."""

    def __init__(self, winner, deleted_after_write=False):
        super().__init__()
        self.winner = winner
        self.deleted_after_write = deleted_after_write
        self.reads = 0

    def get(self, key):
        self.reads += 1
        if self.reads == 1:
            self.data[key] = str(self.winner)
            return None
        if self.reads == 2 and self.deleted_after_write:
            self.data.pop(key, None)   # a clear-all, between the lost SET NX and the read
        return super().get(key)


def test_of_two_first_vectors_the_one_recorded_wins():
    redis = LostRace(winner=6)
    with pytest.raises(VectorDimensionError) as exc_info:
        observe(make_processor(redis), [0.5] * 4)
    assert exc_info.value.context['expected_dimension'] == 6
    assert redis.data[DIMENSION_KEY] == '6'


def test_a_record_deleted_mid_race_is_written_again():
    redis = LostRace(winner=6, deleted_after_write=True)
    observe(make_processor(redis), [0.5] * 4)
    assert redis.data[DIMENSION_KEY] == '4'


def test_node_dimension_returns_the_recorded_value():
    staging = VectorStaging(FakeRedis(), 'node')
    assert staging.node_dimension(4) == 4
    assert staging.node_dimension(10) == 4


def test_a_redis_failure_refuses_the_observe():
    """Without the node's dimension the vector cannot be checked, so it is not accepted."""
    redis = FakeRedis()
    redis.get = Mock(side_effect=ConnectionError("redis down"))
    with pytest.raises(ConnectionError):
        observe(make_processor(redis), [1.0, 0.0, 0.0, 0.0])
    assert staged(redis) == []


def test_mixed_dimensions_in_one_observation_are_still_refused():
    redis = FakeRedis()
    with pytest.raises(VectorDimensionError):
        observe(make_processor(redis), [1.0, 0.0], [1.0, 0.0, 0.0])
    assert redis.data == {}
