"""Vector searches are answered by the store every time, never from worker memory.

Each uvicorn worker has its own VectorSearchEngine. A result cache in it would
outlive a clear-all, purge or learn handled by another worker, and return the
old nearest neighbours as STM symbols.
"""

import asyncio
from unittest.mock import AsyncMock, patch

import numpy as np

from kato.config.vectordb_config import VectorDBConfig
from kato.searches.vector_search_engine import VectorSearchEngine
from kato.storage.vector_store_interface import VectorSearchResult


def _worker(store):
    with patch('kato.searches.vector_search_engine.get_vector_store', return_value=store):
        return VectorSearchEngine(collection_name='vectors_node_kato')


def _hit(name):
    return VectorSearchResult(id=name, score=1.0, payload={'original_name': name})


def test_a_search_after_another_worker_clears_sees_the_cleared_collection():
    async def scenario():
        store = AsyncMock()
        worker_a, worker_b = _worker(store), _worker(store)
        query = np.array([1.0, 0.0, 0.0])

        store.search.return_value = [_hit('VCTR|old')]
        assert [r.id for r in await worker_a.search(query)] == ['VCTR|old']

        store.delete_all_vectors.return_value = True
        await worker_b.delete_all_vectors()
        store.search.return_value = []

        assert await worker_a.search(query) == []
        assert store.search.await_count == 2

    asyncio.run(scenario())


def test_repeating_a_search_asks_the_store_again():
    async def scenario():
        store = AsyncMock()
        store.search.return_value = []
        worker = _worker(store)
        for _ in range(3):
            await worker.search(np.array([0.5, 0.5]), k=3)
        assert store.search.await_count == 3

    asyncio.run(scenario())


def test_a_config_file_with_a_cache_section_still_loads():
    config = VectorDBConfig.from_dict({'backend': 'qdrant',
                                       'cache': {'enabled': True, 'size': 500}})
    assert config.backend == 'qdrant'
