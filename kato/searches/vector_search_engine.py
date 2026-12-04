"""
Modern Vector Search Engine for KATO

This module provides a high-performance vector search engine that leverages
modern vector databases and optimization techniques.
"""

import asyncio
import logging
import uuid
from typing import Any, Optional, Union

try:
    import numpy as np
    HAS_NUMPY = True
except (ImportError, AttributeError):
    HAS_NUMPY = False
    # Create a mock numpy for testing
    class np:
        ndarray = list
        @staticmethod
        def array(x):
            return x
        @staticmethod
        def linalg_norm(x):
            return sum(i**2 for i in x) ** 0.5
import hashlib
import time
from collections import OrderedDict
from dataclasses import dataclass

from ..config.session_config import DEFAULT_VECTOR_SEARCH_LIMIT
from ..config.vectordb_config import VectorDBConfig, get_vector_db_config
from ..representations.vector_object import VectorObject
from ..storage import VectorBatch, VectorSearchResult, get_vector_store

logger = logging.getLogger('kato.searches.vector_engine')

# Key used to store original VCTR|hash name in Qdrant payload
VCTR_PAYLOAD_KEY = 'vctr_name'


def _vctr_name_to_qdrant_id(vctr_name: str) -> str:
    """Convert VCTR|hash name to a deterministic UUID for Qdrant storage.

    Qdrant requires point IDs to be UUIDs or integers. VCTR|hash names
    contain a pipe character and are not valid UUIDs, so we use uuid5
    to create a deterministic UUID from the name.
    """
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, vctr_name))


def _restore_vctr_names(results: list) -> list:
    """Restore original VCTR|hash names from Qdrant payload on search results."""
    for r in results:
        if r.payload and VCTR_PAYLOAD_KEY in r.payload:
            r.id = r.payload[VCTR_PAYLOAD_KEY]
    return results


@dataclass
class SearchMetrics:
    """Metrics for search performance monitoring"""
    search_time_ms: float
    vectors_scanned: int
    cache_hit: bool
    backend: str

    def log_metrics(self):
        """Log search metrics"""
        logger.debug(
            f"Search metrics: time={self.search_time_ms:.2f}ms, "
            f"scanned={self.vectors_scanned}, cache_hit={self.cache_hit}, "
            f"backend={self.backend}"
        )


class VectorSearchEngine:
    """
    Modern vector search engine with caching, batching, and optimization.

    Features:
    - Automatic backend selection based on configuration
    - Result caching for frequently searched vectors
    - Batch processing for efficiency
    - Async operations for better concurrency
    - Automatic fallback to legacy search if needed
    """

    def __init__(
        self,
        config: Optional[VectorDBConfig] = None,
        collection_name: str = "kato_vectors",
        enable_cache: bool = True,
        cache_size: int = 1000
    ):
        """
        Initialize vector search engine.

        Args:
            config: Vector database configuration
            collection_name: Name of the vector collection
            enable_cache: Whether to enable result caching
            cache_size: Maximum number of cached results
        """
        self.config = config or get_vector_db_config()
        self.collection_name = collection_name
        self.enable_cache = enable_cache and self.config.cache.enabled

        # Initialize vector store
        self.store = get_vector_store(config=self.config)

        # Initialize cache if enabled (OrderedDict for LRU eviction)
        self._cache: OrderedDict | None = OrderedDict() if self.enable_cache else None
        self.cache_size = cache_size

        # Performance tracking
        self.total_searches = 0
        self.cache_hits = 0
        self.total_search_time = 0.0

        # Vector dimension tracking (locked on first vector)
        self.locked_dimension = None
        self._collection_initialized = False

        # Ensure async event loop exists
        try:
            self._loop = asyncio.get_event_loop()
        except RuntimeError:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)

        logger.info(
            f"Initialized vector search engine: backend={self.config.backend}, "
            f"collection={collection_name}, cache={self.enable_cache}"
        )

    async def initialize(self) -> bool:
        """
        Initialize the search engine and connect to backend.
        Note: Collection is created on first vector to detect dimension.

        Returns:
            True if initialization successful
        """
        try:
            # Connect to vector store
            if not await self.store.connect():
                logger.error("Failed to connect to vector store")
                return False

            # Check if collection already exists (from previous run)
            if await self.store.collection_exists(self.collection_name):
                # Collection exists, get its dimension
                try:
                    collection_info = await self.store.get_collection_info(self.collection_name)
                    if collection_info and 'vector_dim' in collection_info:
                        self.locked_dimension = collection_info['vector_dim']
                        self._collection_initialized = True
                        logger.info(f"Existing collection found with dimension: {self.locked_dimension}")
                except Exception as e:
                    logger.warning(f"Could not get collection info: {e}")

            logger.info("Vector search engine initialized successfully")
            return True

        except Exception as e:
            logger.error(f"Failed to initialize search engine: {e}")
            return False

    def _run_async_in_sync(self, coro):
        """Helper to run async code in sync context, handling event loop issues"""
        import asyncio
        import concurrent.futures

        # Check if we're in an async context
        try:
            asyncio.get_running_loop()
            # We're already in an event loop, need to run in thread
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(asyncio.run, coro)
                return future.result()
        except RuntimeError:
            # No event loop running, can run directly
            return asyncio.run(coro)

    def initialize_sync(self) -> bool:
        """Synchronous wrapper for initialize"""
        return self._run_async_in_sync(self.initialize())

    def _get_vector_dimension(self, vector: Union[np.ndarray, VectorObject]) -> int:
        """
        Get the dimension of a vector.

        Args:
            vector: Vector to check (numpy array or VectorObject)

        Returns:
            Dimension of the vector
        """
        if isinstance(vector, VectorObject):
            return len(vector.vector)
        else:
            return len(vector)

    def _validate_vector_dimension(self, vector: Union[np.ndarray, VectorObject], vector_id: Optional[str] = None) -> int:
        """
        Validate vector dimension against locked dimension.
        If this is the first vector, lock the dimension.

        Args:
            vector: Vector to validate
            vector_id: Optional vector ID for error messages

        Returns:
            Dimension of the vector

        Raises:
            VectorDimensionError: If dimension doesn't match locked dimension
        """
        from ..exceptions import VectorDimensionError

        dim = self._get_vector_dimension(vector)

        if self.locked_dimension is None:
            # First vector - lock the dimension
            self.locked_dimension = dim
            logger.info(f"Locked vector dimension to {dim}D for collection {self.collection_name}")
        elif dim != self.locked_dimension:
            # Dimension mismatch
            error_msg = (
                f"Vector dimension mismatch: expected {self.locked_dimension}D, "
                f"got {dim}D for vector '{vector_id or 'unknown'}'"
            )
            logger.error(error_msg)
            raise VectorDimensionError(
                message=error_msg,
                expected_dim=self.locked_dimension,
                actual_dim=dim,
                vector_name=vector_id
            )

        return dim

    async def _ensure_collection_with_dimension(self, dimension: int) -> bool:
        """
        Ensure collection exists with the specified dimension.

        Args:
            dimension: Vector dimension for the collection

        Returns:
            True if collection ready, False otherwise
        """
        if self._collection_initialized:
            return True

        try:
            if not await self.store.ensure_collection(
                self.collection_name,
                dimension,
                distance=self.config.similarity_metric
            ):
                logger.error(f"Failed to create collection: {self.collection_name}")
                return False

            self._collection_initialized = True
            logger.info(f"Created collection {self.collection_name} with dimension {dimension}")
            return True

        except Exception as e:
            logger.error(f"Failed to ensure collection: {e}")
            return False

    async def add_vector(
        self,
        vector: Union[np.ndarray, VectorObject],
        vector_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None
    ) -> bool:
        """
        Add a vector to the search index.
        First vector locks the dimension for all subsequent vectors.

        Args:
            vector: Vector to add (numpy array or VectorObject)
            vector_id: Optional ID for the vector
            metadata: Optional metadata to store with vector

        Returns:
            True if addition successful

        Raises:
            VectorDimensionError: If vector dimension doesn't match locked dimension
        """
        # Convert VectorObject if needed
        if isinstance(vector, VectorObject):
            vector_array = vector.vector
            vector_id = vector_id or vector.name
        else:
            vector_array = vector
            if vector_id is None:
                # Generate ID from vector hash
                vector_hash = hashlib.sha1(str(vector_array).encode(), usedforsecurity=False).hexdigest()
                vector_id = f"VCTR|{vector_hash}"

        # Convert VCTR|hash to deterministic UUID for Qdrant and store original in payload
        original_name = vector_id
        vector_id = _vctr_name_to_qdrant_id(original_name)
        metadata = dict(metadata) if metadata else {}
        metadata[VCTR_PAYLOAD_KEY] = original_name

        # Validate and lock dimension (raises VectorDimensionError if mismatch)
        dimension = self._validate_vector_dimension(vector, original_name)

        # Ensure collection exists with this dimension
        if not await self._ensure_collection_with_dimension(dimension):
            logger.error(f"Failed to ensure collection for dimension {dimension}")
            return False

        # Add to vector store
        try:
            success = await self.store.add_vector(
                self.collection_name,
                vector_id,
                vector_array,
                metadata
            )

            # Invalidate cache for this vector
            if self._cache:
                self._cache.pop(vector_id, None)

            return success

        except Exception as e:
            logger.error(f"Failed to add vector: {e}")
            raise  # Re-raise to preserve exception type

    def add_vector_sync(
        self,
        vector: Union[np.ndarray, VectorObject],
        vector_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None
    ) -> bool:
        """Synchronous wrapper for add_vector"""
        return self._run_async_in_sync(
            self.add_vector(vector, vector_id, metadata)
        )

    async def add_vectors_batch(
        self,
        vectors: list[Union[np.ndarray, VectorObject]],
        vector_ids: Optional[list[str]] = None,
        metadata: Optional[list[dict[str, Any]]] = None
    ) -> tuple[int, list[str]]:
        """
        Add multiple vectors in batch.
        All vectors must match the locked dimension.

        Args:
            vectors: List of vectors to add
            vector_ids: Optional list of IDs
            metadata: Optional list of metadata dicts

        Returns:
            Tuple of (number added successfully, list of failed IDs)

        Raises:
            VectorDimensionError: If any vector dimension doesn't match locked dimension
        """
        # Prepare batch
        if vector_ids is None:
            vector_ids = []
            for v in vectors:
                if isinstance(v, VectorObject):
                    vector_ids.append(v.name)
                else:
                    vector_hash = hashlib.sha1(str(v).encode(), usedforsecurity=False).hexdigest()
                    vector_ids.append(f"VCTR|{vector_hash}")

        # Convert VCTR|hash names to deterministic UUIDs, store originals in payload
        original_names = list(vector_ids)
        vector_ids = [_vctr_name_to_qdrant_id(name) for name in original_names]
        if metadata is None:
            metadata = [{VCTR_PAYLOAD_KEY: name} for name in original_names]
        else:
            metadata = [dict(m, **{VCTR_PAYLOAD_KEY: name}) if m else {VCTR_PAYLOAD_KEY: name}
                        for m, name in zip(metadata, original_names)]

        # Validate dimensions for all vectors and convert to arrays
        vector_arrays = []
        dimension = None
        for i, v in enumerate(vectors):
            vid = original_names[i] if i < len(original_names) else None
            # Validate dimension (this will lock on first vector)
            dim = self._validate_vector_dimension(v, vid)
            if dimension is None:
                dimension = dim

            # Convert to numpy array
            if isinstance(v, VectorObject):
                vector_arrays.append(v.vector)
            else:
                vector_arrays.append(v)

        # Ensure collection exists with this dimension
        if dimension and not await self._ensure_collection_with_dimension(dimension):
            logger.error(f"Failed to ensure collection for dimension {dimension}")
            return 0, original_names

        # Create batch
        try:
            batch = VectorBatch(
                ids=vector_ids,
                vectors=np.array(vector_arrays),
                payloads=metadata
            )

            # Add batch to store
            success_count, failed_ids = await self.store.add_vectors(
                self.collection_name,
                batch
            )

            # Invalidate cache for added vectors
            if self._cache:
                for vid in vector_ids:
                    self._cache.pop(vid, None)

            logger.info(f"Added {success_count}/{len(vectors)} vectors to index")
            return success_count, failed_ids

        except Exception as e:
            logger.error(f"Failed to add vector batch: {e}")
            return 0, vector_ids if vector_ids else []

    def add_vectors_batch_sync(
        self,
        vectors: list[Union[np.ndarray, VectorObject]],
        vector_ids: Optional[list[str]] = None,
        metadata: Optional[list[dict[str, Any]]] = None
    ) -> tuple[int, list[str]]:
        """Synchronous wrapper for add_vectors_batch"""
        return self._run_async_in_sync(
            self.add_vectors_batch(vectors, vector_ids, metadata)
        )

    async def search(
        self,
        query_vector: Union[np.ndarray, VectorObject],
        k: int = 3,
        filter: Optional[dict[str, Any]] = None,
        include_vectors: bool = False,
        use_cache: bool = True
    ) -> list[VectorSearchResult]:
        """
        Search for similar vectors.

        Args:
            query_vector: Query vector
            k: Number of results to return
            filter: Optional metadata filter
            include_vectors: Whether to include vector data in results
            use_cache: Whether to use cache for this search

        Returns:
            List of search results
        """
        start_time = time.time()
        cache_hit = False

        try:
            # Convert VectorObject if needed
            if isinstance(query_vector, VectorObject):
                query_array = query_vector.vector
                query_id = query_vector.name
            else:
                query_array = query_vector
                query_hash = hashlib.sha1(str(query_array).encode(), usedforsecurity=False).hexdigest()
                query_id = f"VCTR|{query_hash}"

            # Check cache
            cache_key = None
            if use_cache and self._cache:
                cache_key = self._make_cache_key(query_id, k, filter)
                if cache_key in self._cache:
                    self._cache.move_to_end(cache_key)
                    cache_hit = True
                    self.cache_hits += 1
                    results = self._cache[cache_key]
                    logger.debug(f"Cache hit for query: {query_id[:20]}...")
                else:
                    # Perform search
                    results = await self.store.search(
                        self.collection_name,
                        query_array,
                        limit=k,
                        filter=filter,
                        include_vectors=include_vectors
                    )

                    # Update cache
                    self._update_cache(cache_key, results)
            else:
                # Perform search without cache
                results = await self.store.search(
                    self.collection_name,
                    query_array,
                    limit=k,
                    filter=filter,
                    include_vectors=include_vectors
                )

            # Restore original VCTR|hash names from payload
            _restore_vctr_names(results)

            # Update metrics
            search_time = (time.time() - start_time) * 1000  # Convert to ms
            self.total_searches += 1
            self.total_search_time += search_time

            # Log metrics
            metrics = SearchMetrics(
                search_time_ms=search_time,
                vectors_scanned=len(results),
                cache_hit=cache_hit,
                backend=self.config.backend
            )
            metrics.log_metrics()

            return results

        except Exception as e:
            logger.error(f"Search failed: {e}")
            return []

    def search_sync(
        self,
        query_vector: Union[np.ndarray, VectorObject],
        k: int = 3,
        filter: Optional[dict[str, Any]] = None,
        include_vectors: bool = False,
        use_cache: bool = True
    ) -> list[VectorSearchResult]:
        """Synchronous wrapper for search"""
        import asyncio
        try:
            # Try to get current running loop
            loop = asyncio.get_running_loop()
            if loop == self._loop:
                # We're in the same loop, need to handle differently
                # Create a future and run the coroutine in a thread
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future = executor.submit(
                        asyncio.run,
                        self.search(query_vector, k, filter, include_vectors, use_cache)
                    )
                    return future.result()
            else:
                # Different loop, can use run_until_complete
                return self._loop.run_until_complete(
                    self.search(query_vector, k, filter, include_vectors, use_cache)
                )
        except RuntimeError:
            # No loop running, safe to use run_until_complete
            return self._loop.run_until_complete(
                self.search(query_vector, k, filter, include_vectors, use_cache)
        )

    async def batch_search(
        self,
        query_vectors: list[Union[np.ndarray, VectorObject]],
        k: int = 3,
        filter: Optional[dict[str, Any]] = None,
        include_vectors: bool = False
    ) -> list[list[VectorSearchResult]]:
        """
        Search for multiple query vectors in batch.

        Args:
            query_vectors: List of query vectors
            k: Number of results per query
            filter: Optional metadata filter
            include_vectors: Whether to include vector data

        Returns:
            List of result lists, one per query
        """
        try:
            # Convert to numpy arrays
            query_arrays = []
            for v in query_vectors:
                if isinstance(v, VectorObject):
                    query_arrays.append(v.vector)
                else:
                    query_arrays.append(v)

            # Perform batch search
            results = await self.store.batch_search(
                self.collection_name,
                np.array(query_arrays),
                limit=k,
                filter=filter,
                include_vectors=include_vectors
            )

            # Restore original VCTR|hash names from payload
            for result_list in results:
                _restore_vctr_names(result_list)

            return results

        except Exception as e:
            logger.error(f"Batch search failed: {e}")
            return [[] for _ in query_vectors]

    def batch_search_sync(
        self,
        query_vectors: list[Union[np.ndarray, VectorObject]],
        k: int = 3,
        filter: Optional[dict[str, Any]] = None,
        include_vectors: bool = False
    ) -> list[list[VectorSearchResult]]:
        """Synchronous wrapper for batch_search"""
        return self._run_async_in_sync(
            self.batch_search(query_vectors, k, filter, include_vectors)
        )

    async def find_nearest_neighbors(
        self,
        vector: Union[np.ndarray, VectorObject],
        k: int = 3,
        exclude_self: bool = True
    ) -> list[tuple[str, float]]:
        """
        Find k nearest neighbors for a vector.

        Args:
            vector: Query vector
            k: Number of neighbors
            exclude_self: Whether to exclude the query vector itself

        Returns:
            List of (vector_id, distance) tuples
        """
        # Search for k+1 if excluding self
        search_k = k + 1 if exclude_self else k

        # search() already restores VCTR names via _restore_vctr_names
        results = await self.search(vector, search_k, include_vectors=False)

        # Convert to simple format (IDs are already restored VCTR|hash names)
        neighbors = [(r.id, r.score) for r in results]

        # Exclude self if needed
        if exclude_self and isinstance(vector, VectorObject):
            neighbors = [(id, score) for id, score in neighbors if id != vector.name]

        return neighbors[:k]

    def find_nearest_neighbors_sync(
        self,
        vector: Union[np.ndarray, VectorObject],
        k: int = 3,
        exclude_self: bool = True
    ) -> list[tuple[str, float]]:
        """Synchronous wrapper for find_nearest_neighbors"""
        return self._run_async_in_sync(
            self.find_nearest_neighbors(vector, k, exclude_self)
        )

    async def update_vector(
        self,
        vector_id: str,
        vector: Optional[np.ndarray] = None,
        metadata: Optional[dict[str, Any]] = None
    ) -> bool:
        """Update a vector and/or its metadata"""
        qdrant_id = _vctr_name_to_qdrant_id(vector_id)
        # Preserve original name in payload
        if metadata is None:
            metadata = {}
        metadata[VCTR_PAYLOAD_KEY] = vector_id
        success = await self.store.update_vector(
            self.collection_name,
            qdrant_id,
            vector,
            metadata
        )

        # Invalidate cache
        if self._cache:
            self._cache.pop(vector_id, None)

        return success

    async def delete_vector(self, vector_id: str) -> bool:
        """Delete a vector from the index"""
        qdrant_id = _vctr_name_to_qdrant_id(vector_id)
        success = await self.store.delete_vector(
            self.collection_name,
            qdrant_id
        )

        # Invalidate cache
        if self._cache:
            self._cache.pop(vector_id, None)

        return success

    async def delete_collection(self) -> bool:
        """
        Delete the entire Qdrant collection for this search engine.

        This permanently removes all vectors and metadata for this collection.
        Used during processor cleanup to prevent resource leaks.

        Returns:
            True if deletion successful, False otherwise
        """
        try:
            success = await self.store.delete_collection(self.collection_name)
            if success:
                logger.info(f"Deleted Qdrant collection: {self.collection_name}")
                # Clear cache
                if self._cache:
                    self._cache.clear()
            return success
        except Exception as e:
            logger.error(f"Error deleting collection {self.collection_name}: {e}")
            return False

    def delete_collection_sync(self) -> bool:
        """Synchronous wrapper for delete_collection"""
        return self._run_async_in_sync(self.delete_collection())

    async def delete_all_vectors(self) -> None:
        """Delete every vector in this collection, keeping the collection.

        Raises:
            StorageError: If the store did not confirm the deletion. A clear
                that reports success while vectors remain is the failure this
                exists to prevent, so it is never swallowed.
        """
        from ..exceptions import StorageError

        if self._cache:
            self._cache.clear()
        if not await self.store.delete_all_vectors(self.collection_name):
            raise StorageError(
                storage_type="qdrant",
                operation="delete_all_vectors",
                resource_id=self.collection_name,
                message=f"Failed to delete vectors from collection {self.collection_name}",
            )
        logger.info(f"Deleted all vectors from collection: {self.collection_name}")

    def delete_all_vectors_sync(self) -> None:
        """Synchronous wrapper for delete_all_vectors"""
        return self._run_async_in_sync(self.delete_all_vectors())

    async def delete_vectors_by_name(self, vector_names: list[str]) -> list[str]:
        """Delete vectors by their VCTR|hash names.

        Returns:
            The names that could not be deleted (empty on success). An absent
            collection holds none of them, so that is success.
        """
        if not vector_names:
            return []
        if self._cache:
            self._cache.clear()
        if not await self.store.collection_exists(self.collection_name):
            return []
        ids = [_vctr_name_to_qdrant_id(name) for name in vector_names]
        id_to_name = dict(zip(ids, vector_names))
        _, failed_ids = await self.store.delete_vectors(self.collection_name, ids)
        return [id_to_name.get(i, i) for i in failed_ids]

    def delete_vectors_by_name_sync(self, vector_names: list[str]) -> list[str]:
        """Synchronous wrapper for delete_vectors_by_name"""
        return self._run_async_in_sync(self.delete_vectors_by_name(vector_names))

    async def existing_names(self, vector_names: list[str]) -> set[str]:
        """The names among `vector_names` that have a point in the collection."""
        if not vector_names:
            return set()
        if not await self.store.collection_exists(self.collection_name):
            return set()
        id_to_name = {_vctr_name_to_qdrant_id(name): name for name in vector_names}
        results = await self.store.get_vectors(
            self.collection_name, list(id_to_name), include_vectors=False
        )
        return {id_to_name[r.id] for r in results if r.id in id_to_name}

    def existing_names_sync(self, vector_names: list[str]) -> set[str]:
        """Synchronous wrapper for existing_names"""
        return self._run_async_in_sync(self.existing_names(vector_names))

    async def get_stats(self) -> dict[str, Any]:
        """Get search engine statistics"""
        collection_info = await self.store.get_collection_info(self.collection_name)

        stats = {
            'backend': self.config.backend,
            'collection': self.collection_name,
            'total_vectors': collection_info.get('vectors_count', 0),
            'vector_dim': collection_info.get('vector_dim'),
            'total_searches': self.total_searches,
            'cache_hits': self.cache_hits,
            'cache_hit_rate': self.cache_hits / self.total_searches if self.total_searches > 0 else 0,
            'avg_search_time_ms': self.total_search_time / self.total_searches if self.total_searches > 0 else 0,
            'cache_size': len(self._cache) if self._cache else 0,
            'collection_info': collection_info
        }

        return stats

    def get_stats_sync(self) -> dict[str, Any]:
        """Synchronous wrapper for get_stats"""
        return self._run_async_in_sync(self.get_stats())

    async def optimize(self) -> bool:
        """Optimize the vector index for better performance"""
        return await self.store.optimize_collection(self.collection_name)

    def clear_cache(self):
        """Clear the search cache.

        Synchronous on purpose: the body does no I/O, and as a coroutine it was
        a footgun — its only caller, the sync ``clearPatternsFromRAM`` below,
        called it without awaiting, so the cache was never actually cleared and
        Python emitted "coroutine 'clear_cache' was never awaited" on every
        clear-all. Stale vectors then survived the clear.
        """
        if self._cache:
            self._cache.clear()
            logger.info("Cleared search cache")

    async def close(self):
        """Close the search engine and clean up resources"""
        await self.store.disconnect()
        if self._cache:
            self._cache.clear()
        logger.info("Vector search engine closed")

    def close_sync(self):
        """Synchronous wrapper for close"""
        return self._run_async_in_sync(self.close())

    # Helper methods
    def _make_cache_key(
        self,
        query_id: str,
        k: int,
        filter: Optional[dict[str, Any]]
    ) -> str:
        """Create a cache key for a search query"""
        filter_str = str(sorted(filter.items())) if filter else ""
        return f"{query_id}:{k}:{filter_str}"

    def _update_cache(self, key: str, results: list[VectorSearchResult]):
        """Update the cache with new results, enforcing LRU eviction at cache_size."""
        if self._cache is None:
            return

        self._cache[key] = results
        self._cache.move_to_end(key)
        # Evict oldest entries until within limit
        while len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)


class VectorIndexer:
    """
    Modern implementation of Vector Indexer.

    Indexes vectors and performs similarity search using the modern
    vector search engine for better performance.
    """

    def __init__(self, procs: int = 1, vectors_kb=None, processor_id: str = None):
        """Initialize Vector Indexer with isolated collection

        Args:
            procs: Number of processors (kept for compatibility but not used)
            vectors_kb: Vector knowledge base (kept for compatibility)
            processor_id: Unique processor ID for Qdrant collection isolation
        """
        self.procs = procs  # Kept for compatibility but not used
        self.vectors_kb = vectors_kb  # Kept for compatibility
        self.processor_id = processor_id or "default"
        # Use processor_id in collection name for complete isolation
        collection_name = f"vectors_{self.processor_id}"
        self.engine = VectorSearchEngine(collection_name=collection_name)
        self.initialized = False

        # Compatibility attributes
        self.datasubset = []

    def initialize(self):
        """Initialize the search engine"""
        if not self.initialized:
            self.initialized = self.engine.initialize_sync()
            if not self.initialized:
                logger.error("Failed to initialize Vector Indexer")

    def loadMemoryIntoRAM(self, vectors_dict: dict[str, VectorObject]):
        """Load vectors into the search index"""
        self.initialize()

        # Convert to lists for batch addition
        vector_ids = []
        vector_arrays = []

        for vector_id, vector_obj in vectors_dict.items():
            vector_ids.append(vector_id)
            vector_arrays.append(vector_obj.vector)

        # Add vectors in batch
        if vector_arrays:
            success, failed = self.engine.add_vectors_batch_sync(
                vector_arrays,
                vector_ids
            )
            logger.info(f"Loaded {success}/{len(vector_arrays)} vectors into vector index")

        # Update compatibility attribute
        self.datasubset = list(vectors_dict.values())

    def clearPatternsFromRAM(self):
        """Clear the search index"""
        self.engine.clear_cache()
        self.datasubset = []

    def clear_all_vectors(self) -> None:
        """Delete every vector this node holds in Qdrant; raises on failure."""
        self.initialize()
        self.engine.delete_all_vectors_sync()
        self.datasubset = []

    def delete_vectors(self, vector_names: list[str]) -> list[str]:
        """Delete the named VCTR|hash vectors; returns the names that failed."""
        if not vector_names:
            return []
        self.initialize()
        return self.engine.delete_vectors_by_name_sync(list(vector_names))

    def existing_names(self, vector_names: list[str]) -> set[str]:
        """The names among `vector_names` already indexed in Qdrant."""
        if not vector_names:
            return set()
        self.initialize()
        return self.engine.existing_names_sync(list(vector_names))

    def assignNewlyLearnedToWorkers(self, new_vectors) -> list[str]:
        """Add newly learned vectors to the Qdrant search index.

        Returns the names that could not be indexed, so the caller can keep
        them staged for a later learn instead of losing them.
        """
        if not new_vectors:
            return []
        self.initialize()
        failed: list[str] = []
        for vector_obj in new_vectors:
            try:
                if not self.engine.add_vector_sync(vector_obj):
                    failed.append(vector_obj.name)
                    logger.warning(f"Failed to index vector {vector_obj.name}")
            except Exception as e:
                failed.append(vector_obj.name)
                logger.warning(f"Failed to index vector {vector_obj.name}: {type(e).__name__}: {e}")
        if failed:
            logger.error(f"Failed to index {len(failed)}/{len(new_vectors)} vectors to Qdrant")
        else:
            logger.info(f"Indexed {len(new_vectors)} vectors to Qdrant")
        return failed

    def findNearestResults(
        self,
        query_vector: VectorObject,
        k: int = DEFAULT_VECTOR_SEARCH_LIMIT,
    ) -> list[VectorSearchResult]:
        """Return ordered nearest-vector results without discarding scores."""
        self.initialize()

        return self.engine.search_sync(
            query_vector,
            k=k,
            include_vectors=False
        )

    def findNearestPoints(
        self,
        query_vector: VectorObject,
        k: int = DEFAULT_VECTOR_SEARCH_LIMIT,
    ) -> list[str]:
        """Return nearest vector IDs while preserving the legacy interface."""
        results = self.findNearestResults(query_vector, k=k)

        # Return vector IDs
        return [r.id for r in results]

    def delete_collection(self):
        """
        Delete the Qdrant collection for this processor.

        This permanently removes all vectors and metadata for this processor.
        Used during processor cleanup to prevent resource leaks.
        """
        try:
            success = self.engine.delete_collection_sync()
            if success:
                logger.info(f"Deleted Qdrant collection for processor {self.processor_id}")
            return success
        except Exception as e:
            logger.error(f"Error deleting Qdrant collection for processor {self.processor_id}: {e}")
            return False

    def __del__(self):
        """Cleanup on deletion"""
        # Don't try to close in destructor - causes issues with async event loops
        # The engine should be explicitly closed when needed
        pass
