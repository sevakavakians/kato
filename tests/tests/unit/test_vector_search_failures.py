"""A vector store that cannot answer raises; one with no collection answers "nothing"."""

import asyncio
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest

from kato.exceptions import ObservationError, StorageError, ValidationError
from kato.searches.vector_search_engine import VectorIndexer
from kato.storage.qdrant_store import QdrantStore
from kato.workers.observation_processor import ObservationProcessor


class _QdrantAnswer(Exception):
    def __init__(self, status_code):
        self.status_code = status_code


def _store(error) -> QdrantStore:
    store = QdrantStore.__new__(QdrantStore)
    store.client = Mock()
    store.client.search.side_effect = error
    return store


def _indexer(**store) -> VectorIndexer:
    indexer = VectorIndexer(processor_id="n")
    indexer.initialized = True
    indexer.engine.store = AsyncMock(**store)
    return indexer


def test_a_missing_collection_has_no_neighbours():
    assert asyncio.run(_store(_QdrantAnswer(404)).search("vectors_n", np.array([1.0]))) == []


@pytest.mark.parametrize("error", [_QdrantAnswer(500), ConnectionError("down"), TimeoutError()])
def test_any_other_failure_of_a_search_is_a_storage_error(error):
    with pytest.raises(StorageError) as raised:
        asyncio.run(_store(error).search("vectors_n", np.array([1.0])))
    assert raised.value.context["storage_type"] == "qdrant"


def test_the_failure_reaches_both_the_async_and_the_sync_caller():
    down = StorageError(storage_type="qdrant", operation="search_vectors")
    indexer = _indexer(**{"search.side_effect": down})
    with pytest.raises(StorageError):
        asyncio.run(indexer.find_nearest_results_async(np.array([1.0])))
    with pytest.raises(StorageError):
        indexer.findNearestPoints(np.array([1.0]))


@pytest.mark.parametrize("read", [lambda i: asyncio.run(i.expected_dimension_async()), lambda i: i.expected_dimension()])
def test_an_unknown_dimension_is_none_only_when_there_is_no_collection(read):
    assert read(_indexer(**{"collection_exists.return_value": False})) is None
    known = _indexer(**{"collection_exists.return_value": True, "get_collection_info.return_value": {"vector_dim": 7}})
    assert read(known) == 7 and known.engine.locked_dimension == 7
    for down in ({"collection_exists.side_effect": StorageError(storage_type="qdrant", operation="x")},
                 {"collection_exists.return_value": True, "get_collection_info.return_value": {}}):
        indexer = _indexer(**down)
        with pytest.raises(StorageError):
            read(indexer)
        assert indexer.engine.locked_dimension is None


def test_process_vectors_keeps_a_storage_error_and_wraps_the_unknown():
    vectors = Mock()
    processor = ObservationProcessor(vectors, Mock(), Mock(), Mock(), True, 0)
    for raised, expected in ((StorageError(storage_type="qdrant", operation="x"), StorageError),
                             (RuntimeError("?"), ObservationError)):
        vectors.process_async = AsyncMock(side_effect=raised)
        with pytest.raises(expected):
            asyncio.run(processor.process_vectors([[1.0]]))


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
def test_a_vector_with_a_number_qdrant_cannot_hold_is_invalid(number):
    processor = ObservationProcessor(Mock(), Mock(), Mock(), Mock(), True, 0)
    with pytest.raises(ValidationError):
        processor.validate_observation({"strings": [], "vectors": [[1.0, number]], "emotives": {}})
