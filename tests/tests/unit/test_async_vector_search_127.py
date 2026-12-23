"""Backlog item 127 (DECISION-107): an observe's vector step awaits Qdrant.

An observe with vectors asked Qdrant for the node's dimension and the nearest
vectors through synchronous wrappers on the worker's event loop, so a stalled
Qdrant held every request of the worker. The observe path now awaits the
store's async calls end to end (VectorProcessor.process_async ->
VectorIndexer.find_nearest_results_async -> VectorSearchEngine.search), which
run the Qdrant client on an executor. The sync wrappers stay for sync callers.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fixtures.fake_redis import FakeRedis

from kato.config.session_config import VECTOR_EVENT_MODE_SELF_ONLY
from kato.searches.vector_search_engine import VectorIndexer
from kato.storage.vector_staging import VectorStaging
from kato.workers.vector_processor import VectorProcessor


def _processor(neighbours=()):
    processor = VectorProcessor.__new__(VectorProcessor)
    indexer = Mock()
    indexer.expected_dimension.side_effect = AssertionError("the sync dimension read was called")
    indexer.findNearestPoints.side_effect = AssertionError("the sync search was called")
    indexer.findNearestResults.side_effect = AssertionError("the sync search was called")
    indexer.expected_dimension_async = AsyncMock(return_value=None)
    indexer.find_nearest_results_async = AsyncMock(
        return_value=[SimpleNamespace(id=n, score=0.1) for n in neighbours])
    processor.vector_indexer = indexer
    processor.vector_staging = VectorStaging(FakeRedis(), 'node')
    processor.default_staging_ttl = 3600
    return processor


def test_the_async_path_awaits_qdrant_and_never_calls_the_sync_wrappers():
    processor = _processor(neighbours=['VCTR|' + 'n' * 40])
    symbols, diagnostics = asyncio.run(processor.process_async([[1.0, 2.0, 3.0]]))
    processor.vector_indexer.expected_dimension_async.assert_awaited_once()
    processor.vector_indexer.find_nearest_results_async.assert_awaited_once()
    assert 'VCTR|' + 'n' * 40 in symbols and len(symbols) == 2
    assert diagnostics is None


def test_the_async_path_names_the_same_symbols_as_the_sync_path():
    neighbour = 'VCTR|' + 'n' * 40
    async_symbols, _ = asyncio.run(_processor([neighbour]).process_async([[1.0, 2.0, 3.0]]))

    sync = _processor()
    sync.vector_indexer.expected_dimension.side_effect = None
    sync.vector_indexer.expected_dimension.return_value = None
    sync.vector_indexer.findNearestPoints.side_effect = None
    sync.vector_indexer.findNearestPoints.return_value = [neighbour]
    assert sync.process([[1.0, 2.0, 3.0]]) == async_symbols


def test_self_only_mode_does_not_search():
    processor = _processor()
    symbols, _ = asyncio.run(processor.process_async(
        [[1.0, 2.0, 3.0]], vector_event_mode=VECTOR_EVENT_MODE_SELF_ONLY))
    processor.vector_indexer.find_nearest_results_async.assert_not_awaited()
    assert len(symbols) == 1


def test_diagnostics_come_from_the_awaited_search():
    processor = _processor(neighbours=['VCTR|' + 'n' * 40])
    _, diagnostics = asyncio.run(processor.process_async([[1.0, 2.0, 3.0]], include_search_results=True))
    assert diagnostics['search_performed'] is True
    assert diagnostics['matches'][0]['vctr_id'] == 'VCTR|' + 'n' * 40, diagnostics['matches']


def test_the_indexer_awaits_the_engine_instead_of_its_sync_wrappers():
    indexer = VectorIndexer.__new__(VectorIndexer)
    indexer.initialized = False
    engine = Mock()
    engine.initialize_sync.side_effect = AssertionError("initialize_sync was called")
    engine.search_sync.side_effect = AssertionError("search_sync was called")
    engine.initialize = AsyncMock(return_value=True)
    engine.search = AsyncMock(return_value=['result'])
    engine.locked_dimension = None
    engine.collection_name = 'vectors_node'
    engine.store.collection_exists = AsyncMock(return_value=True)
    engine.store.get_collection_info = AsyncMock(return_value={'vector_dim': 3})
    indexer.engine = engine

    assert asyncio.run(indexer.find_nearest_results_async(Mock(), k=5)) == ['result']
    engine.initialize.assert_awaited_once()
    engine.search.assert_awaited_once()
    assert asyncio.run(indexer.expected_dimension_async()) == 3
    assert engine.locked_dimension == 3
