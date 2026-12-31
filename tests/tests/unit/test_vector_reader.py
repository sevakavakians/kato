"""VectorReader and the exact values KATO keeps beside each vector in Qdrant."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
from fixtures.fake_redis import FakeRedis

from kato.exceptions import StorageError, ValidationError, VectorDimensionError
from kato.exceptions.handlers import _json_safe
from kato.representations.vector_object import VectorObject, vector_name
from kato.searches.vector_reader import VectorReader, _threshold_beyond, distance_of
from kato.searches.vector_search_engine import VectorSearchEngine, decode_values, encode_values
from kato.storage.qdrant_store import QdrantStore
from kato.storage.vector_staging import VectorStaging


class FakeStore:
    """Answers read_nearest as Qdrant does: the threshold itself is left out,
    and vectors at one distance come in no useful order."""

    def __init__(self, scores, metric='euclidean'):
        self.scores, self.metric, self.asked = scores, metric, []

    async def read_dimension(self, _collection):
        return 2

    async def read_nearest(self, _collection, _query, *, limit, score_threshold=None, exact=False, **_kwargs):
        self.asked.append((limit, score_threshold, exact))
        sign = 1 if self.metric in ('euclidean', 'manhattan') else -1
        kept = [(n, s) for n, s in self.scores.items()
                if score_threshold is None or sign * s < sign * score_threshold]
        kept.sort(key=lambda item: item[0], reverse=True)          # ties in the wrong order
        kept.sort(key=lambda item: sign * item[1])
        return [SimpleNamespace(id=n, score=s, vector=None, payload={'vctr_name': n}) for n, s in kept[:limit]]


def reader(store, metric='euclidean', staging=None):
    engine = SimpleNamespace(store=store, collection_name='vectors_n', config=SimpleNamespace(similarity_metric=metric))
    return VectorReader(engine, staging)


def nearest(store, metric='euclidean', **bounds):
    return asyncio.run(reader(store, metric).nearest([0.0, 0.0], **bounds))


@pytest.mark.parametrize("vector", [[0.1, 1 / 3, -1e-300], [1, 0, 3], [1e308, -0.0]])
def test_the_kept_values_hash_to_the_vectors_name(vector):
    values = decode_values(encode_values(np.array(vector)))
    assert vector_name(values) == VectorObject(np.array(vector)).name
    assert values.tolist() == [float(v) for v in vector]


def test_both_ways_of_adding_a_vector_keep_its_exact_values():
    engine = VectorSearchEngine.__new__(VectorSearchEngine)
    engine.store, engine.collection_name = AsyncMock(), 'vectors_n'
    engine.locked_dimension, engine._collection_initialized = None, True
    vector = VectorObject(np.array([0.1, 0.2]))
    engine.store.add_vectors.return_value = (1, [])
    asyncio.run(engine.add_vector(vector))
    asyncio.run(engine.add_vectors_batch([vector]))
    one = engine.store.add_vector.await_args.args[3]
    batch = engine.store.add_vectors.await_args.args[1].payloads[0]
    assert one == batch == {'vctr_name': vector.name, 'values_f64': encode_values([0.1, 0.2])}


def test_an_observations_search_asks_for_names_only():
    engine = VectorSearchEngine.__new__(VectorSearchEngine)
    engine.store, engine.collection_name = AsyncMock(), 'vectors_n'
    engine.total_searches, engine.total_search_time = 0, 0.0
    engine.config = SimpleNamespace(backend='qdrant')
    engine.store.search.return_value = []
    asyncio.run(engine.search(np.array([1.0])))
    assert engine.store.search.await_args.kwargs['payload_fields'] == ['vctr_name']


def test_a_plain_search_asks_exactly_what_an_observation_asks():
    store = FakeStore({'a': 1.0, 'b': 2.0})
    found = nearest(store, limit=1)
    assert store.asked == [(1, None, False)] and [m.vector.name for m in found.matches] == ['a']


@pytest.mark.parametrize("metric, tied, far", [('euclidean', 1.0, 2.0), ('cosine', 0.5, 0.1), ('dot', 5.0, 1.0)])
def test_an_exact_search_takes_ties_in_name_order(metric, tied, far):
    store = FakeStore({**{f'n{i}': tied for i in range(6)}, 'z': far}, metric)
    for limit in range(1, 7):
        found = nearest(store, metric, limit=limit, exact=True)
        assert [m.vector.name for m in found.matches] == [f'n{i}' for i in range(limit)]


def test_cosine_distance_bounds_are_not_lost_to_rounding():
    assert distance_of('cosine', 0.7) == 0.3 and distance_of('cosine', 1.0000001) == 0.0
    store = FakeStore({'a': 0.9, 'b': 0.7, 'c': 0.69}, 'cosine')
    assert [m.vector.name for m in nearest(store, 'cosine', max_distance=0.3).matches] == ['a', 'b']


def test_a_threshold_too_large_for_float32_is_left_out():
    assert _threshold_beyond('euclidean', 1e300) is None
    assert _threshold_beyond('euclidean', 0.0) > 0.0 > _threshold_beyond('dot', 0.0)


def test_the_bounds_are_checked():
    with pytest.raises(ValidationError):
        nearest(FakeStore({}))
    with pytest.raises(ValidationError):
        nearest(FakeStore({}, 'dot'), 'dot', max_distance=1.0)
    with pytest.raises(VectorDimensionError):
        asyncio.run(reader(FakeStore({})).nearest([1.0], limit=1))


def test_reading_the_recorded_dimension_never_records_one():
    staging = VectorStaging(FakeRedis(), 'node')
    assert staging.recorded_dimension() is None and staging.client.data == {}
    staging.node_dimension(7)
    assert staging.recorded_dimension() == 7


def test_a_redis_that_cannot_answer_is_a_storage_error():
    store, staging = AsyncMock(), Mock(kb_id='node')
    store.read_points.return_value = []
    staging.fetch.side_effect = ConnectionError('down')
    with pytest.raises(StorageError):
        asyncio.run(reader(store, staging=staging).get('VCTR|x'))


class _Refused(Exception):
    def __init__(self, status_code=None):
        self.status_code = status_code


@pytest.mark.parametrize("read, args, absent", [
    ('read_dimension', {}, None), ('read_count', {}, 0), ('read_points', {'ids': ['x']}, []),
    ('read_page', {'limit': 1}, ([], None)), ('read_nearest', {'query_vector': np.array([1.0]), 'limit': 1}, []),
])
def test_no_collection_is_empty_and_any_other_failure_is_a_storage_error(read, args, absent):
    store = QdrantStore.__new__(QdrantStore)
    store.client = Mock()
    for error, expected in ((_Refused(404), absent), (_Refused(500), StorageError), (_Refused(), StorageError)):
        for call in ('get_collection', 'count', 'retrieve', 'scroll', 'search'):
            getattr(store.client, call).side_effect = error
        if expected is StorageError:
            with pytest.raises(StorageError):
                asyncio.run(getattr(store, read)('vectors_n', **args))
        else:
            assert asyncio.run(getattr(store, read)('vectors_n', **args)) == expected


def test_a_422_can_echo_numbers_json_does_not_have():
    safe = _json_safe({'input': [float('nan'), {'x': float('-inf')}, 1.5, 'a', None]})
    assert json.dumps(safe, allow_nan=False) and safe == {'input': ['nan', {'x': '-inf'}, 1.5, 'a', None]}
