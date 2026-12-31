"""
Qdrant Vector Store Implementation

This module provides a Qdrant-based implementation of the VectorStore interface.
Qdrant is a high-performance vector database written in Rust with excellent
support for filtering, GPU acceleration, and various quantization methods.
"""

import asyncio
import logging
from typing import Any

import numpy as np

from kato.monitoring.instrument import qdrant_answered, timed_call

try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import (
        BinaryQuantization,
        BinaryQuantizationConfig,
        CompressionRatio,
        Distance,
        FieldCondition,
        Filter,
        FilterSelector,
        HnswConfigDiff,
        OptimizersConfigDiff,
        PointStruct,
        ProductQuantization,
        ProductQuantizationConfig,
        ScalarQuantization,
        ScalarQuantizationConfig,
        ScalarType,
        SearchParams,
        SearchRequest,
        UpdateStatus,
        VectorParams,
    )
    QDRANT_AVAILABLE = True
except ImportError:
    QDRANT_AVAILABLE = False
    logging.warning("Qdrant client not installed. Install with: pip install qdrant-client")

from ..config.vectordb_config import QdrantConfig
from ..config.vectordb_config import QuantizationConfig as KatoQuantConfig
from .vector_store_interface import VectorBatch, VectorSearchResult, VectorStore

logger = logging.getLogger('kato.storage.qdrant')


class QdrantStore(VectorStore):
    """
    Qdrant vector store implementation.

    Features:
    - High-performance vector similarity search
    - Rich filtering capabilities
    - Multiple quantization options
    - GPU acceleration support (with appropriate Docker image)
    - Automatic index optimization
    """

    def __init__(self, config: dict[str, Any]):
        """Initialize Qdrant store with configuration"""
        super().__init__(config)

        if not QDRANT_AVAILABLE:
            raise ImportError("Qdrant client not available. Install with: pip install qdrant-client")

        # Extract Qdrant-specific config
        if isinstance(config.get('qdrant'), QdrantConfig):
            self.qdrant_config = config['qdrant']
        else:
            self.qdrant_config = QdrantConfig(**config.get('qdrant', {}))

        # Extract quantization config
        if isinstance(config.get('quantization'), KatoQuantConfig):
            self.quant_config = config['quantization']
        else:
            self.quant_config = KatoQuantConfig(**config.get('quantization', {}))

        # Store connection parameters for lazy initialization
        self.client = None
        self._client_timeout = config.get('search_timeout', 10.0)

        # Distance metric mapping
        self.distance_map = {
            'euclidean': Distance.EUCLID,
            'cosine': Distance.COSINE,
            'dot': Distance.DOT,
            'manhattan': Distance.MANHATTAN
        }

        logger.info(f"Initialized Qdrant store config (client will be created on first use): {self.qdrant_config.get_url()}")

    def _ensure_client(self):
        """
        Ensure QdrantClient is initialized (lazy initialization).
        Creates the client on first use to avoid unnecessary connections.
        """
        if self.client is None:
            client_kwargs = {
                'host': self.qdrant_config.host,
                'port': self.qdrant_config.port,
                'timeout': self._client_timeout,
                'https': self.qdrant_config.https,
            }
            if self.qdrant_config.api_key:
                client_kwargs['api_key'] = self.qdrant_config.api_key
            self.client = QdrantClient(**client_kwargs)
            logger.info(f"Qdrant client created and connected to: {self.qdrant_config.get_url()}")

    async def connect(self) -> bool:
        """Establish connection to Qdrant"""
        try:
            # Ensure client is created (lazy initialization)
            self._ensure_client()

            # Test connection by getting collections
            collections = await self._async_wrapper(self.client.get_collections)
            self._is_connected = True
            logger.info(f"Connected to Qdrant with {len(collections.collections)} collections")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to Qdrant: {e}")
            self._is_connected = False
            return False

    async def disconnect(self) -> bool:
        """Close connection to Qdrant"""
        try:
            # Qdrant client doesn't have explicit disconnect
            self._is_connected = False
            logger.info("Disconnected from Qdrant")
            return True
        except Exception as e:
            logger.error(f"Error during disconnect: {e}")
            return False

    async def create_collection(
        self,
        collection_name: str,
        vector_dim: int,
        **kwargs
    ) -> bool:
        """Create a new Qdrant collection"""
        try:
            self._ensure_client()
            # Get distance metric
            distance = self.distance_map.get(
                kwargs.get('distance', self.qdrant_config.distance),
                Distance.EUCLID
            )

            # Configure HNSW index
            hnsw_config = HnswConfigDiff(
                m=kwargs.get('hnsw_m', 16),
                ef_construct=kwargs.get('hnsw_ef_construct', 128),
                full_scan_threshold=kwargs.get('full_scan_threshold', 10000)
            )

            # Configure optimizers
            optimizers_config = OptimizersConfigDiff(
                deleted_threshold=self.qdrant_config.optimizers.get('deleted_threshold', 0.2),
                vacuum_min_vector_number=self.qdrant_config.optimizers.get('vacuum_min_vector_number', 1000),
                default_segment_number=self.qdrant_config.optimizers.get('default_segment_number', 4),
                max_segment_size=self.qdrant_config.optimizers.get('max_segment_size', 500000),
                memmap_threshold=self.qdrant_config.optimizers.get('memmap_threshold', 20000),
                indexing_threshold=self.qdrant_config.optimizers.get('indexing_threshold', 10000),
                flush_interval_sec=self.qdrant_config.optimizers.get('flush_interval_sec', 5),
            )

            # Configure quantization if enabled
            quantization_config = None
            if self.quant_config.enabled:
                if self.quant_config.type == "scalar":
                    quantization_config = ScalarQuantization(
                        scalar=ScalarQuantizationConfig(
                            type=ScalarType.INT8,
                            quantile=self.quant_config.parameters.get('quantile', 0.99),
                            always_ram=self.quant_config.parameters.get('always_ram', False)
                        )
                    )
                elif self.quant_config.type == "product":
                    compression = self.quant_config.parameters.get('compression', 'x16')
                    compression_ratio = {
                        'x4': CompressionRatio.X4,
                        'x8': CompressionRatio.X8,
                        'x16': CompressionRatio.X16,
                        'x32': CompressionRatio.X32,
                        'x64': CompressionRatio.X64
                    }.get(compression, CompressionRatio.X16)

                    quantization_config = ProductQuantization(
                        product=ProductQuantizationConfig(
                            compression=compression_ratio,
                            always_ram=self.quant_config.parameters.get('always_ram', False)
                        )
                    )
                elif self.quant_config.type == "binary":
                    quantization_config = BinaryQuantization(
                        binary=BinaryQuantizationConfig(
                            always_ram=self.quant_config.parameters.get('always_ram', True)
                        )
                    )

            # Create collection
            success = await self._async_wrapper(
                self.client.create_collection,
                collection_name=collection_name,
                vectors_config=VectorParams(
                    size=vector_dim,
                    distance=distance
                ),
                hnsw_config=hnsw_config,
                optimizers_config=optimizers_config,
                quantization_config=quantization_config,
                on_disk_payload=self.qdrant_config.on_disk_payload
            )

            if success:
                logger.info(f"Created collection '{collection_name}' with dim={vector_dim}, distance={distance}")

            return True

        except Exception as e:
            logger.error(f"Failed to create collection '{collection_name}': {e}")
            return False

    async def delete_collection(self, collection_name: str) -> bool:
        """Delete a Qdrant collection"""
        try:
            self._ensure_client()
            await self._async_wrapper(
                self.client.delete_collection,
                collection_name=collection_name
            )
            logger.info(f"Deleted collection '{collection_name}'")
            return True
        except Exception as e:
            logger.error(f"Failed to delete collection '{collection_name}': {e}")
            return False

    async def collection_exists(self, collection_name: str, *, strict: bool = False) -> bool:
        """Check if a collection exists.

        strict: raise StorageError when Qdrant cannot answer, instead of
        returning False. Deletes must pass True: "absent" means "nothing to
        delete", so an unanswered check read as absent reported a delete as
        done while every point was still there.
        """
        try:
            self._ensure_client()
            collections = await self._async_wrapper(self.client.get_collections)
            return any(c.name == collection_name for c in collections.collections)
        except Exception as e:
            logger.error(f"Failed to check collection existence: {e}")
            if strict:
                from kato.exceptions import StorageError

                raise StorageError(
                    storage_type="qdrant", operation="collection_exists", resource_id=collection_name,
                    message=f"Could not check Qdrant collection {collection_name}: {e}",
                ) from e
            return False

    async def add_vector(
        self,
        collection_name: str,
        vector_id: str,
        vector: np.ndarray,
        payload: dict[str, Any] | None = None
    ) -> bool:
        """Add a single vector to Qdrant"""
        try:
            self._ensure_client()
            point = PointStruct(
                id=vector_id,
                vector=vector.tolist(),
                payload=payload or {}
            )

            result = await self._async_wrapper(
                self.client.upsert,
                collection_name=collection_name,
                points=[point]
            )

            return result.status == UpdateStatus.COMPLETED

        except Exception as e:
            logger.error(f"Failed to add vector {vector_id} to {collection_name}: {type(e).__name__}: {e}")
            return False

    async def add_vectors(
        self,
        collection_name: str,
        batch: VectorBatch
    ) -> tuple[int, list[str]]:
        """Add multiple vectors in batch"""
        try:
            self._ensure_client()
            points = []
            for i in range(batch.size):
                payload = batch.payloads[i] if batch.payloads else {}
                points.append(PointStruct(
                    id=batch.ids[i],
                    vector=batch.vectors[i].tolist(),
                    payload=payload
                ))

            # Qdrant handles batching internally
            result = await self._async_wrapper(
                self.client.upsert,
                collection_name=collection_name,
                points=points,
                wait=True
            )

            if result.status == UpdateStatus.COMPLETED:
                return batch.size, []
            else:
                # Partial failure - need to check which ones failed
                return 0, batch.ids  # Conservative: assume all failed

        except Exception as e:
            logger.error(f"Failed to add batch of {batch.size} vectors: {e}")
            return 0, batch.ids

    async def get_vector(
        self,
        collection_name: str,
        vector_id: str,
        include_vector: bool = True
    ) -> VectorSearchResult | None:
        """Retrieve a vector by ID"""
        try:
            self._ensure_client()
            points = await self._async_wrapper(
                self.client.retrieve,
                collection_name=collection_name,
                ids=[vector_id],
                with_vectors=include_vector,
                with_payload=True
            )

            if not points:
                return None

            point = points[0]
            return VectorSearchResult(
                id=str(point.id),
                score=0.0,  # No score for direct retrieval
                vector=np.array(point.vector) if include_vector and point.vector else None,
                payload=point.payload
            )

        except Exception as e:
            logger.error(f"Failed to get vector {vector_id}: {e}")
            return None

    async def get_vectors(
        self,
        collection_name: str,
        vector_ids: list[str],
        include_vectors: bool = True,
        include_payload: bool = True
    ) -> list[VectorSearchResult]:
        """Retrieve multiple vectors by IDs"""
        try:
            self._ensure_client()
            points = await self._async_wrapper(
                self.client.retrieve,
                collection_name=collection_name,
                ids=vector_ids,
                with_vectors=include_vectors,
                with_payload=include_payload
            )

            results = []
            for point in points:
                results.append(VectorSearchResult(
                    id=str(point.id),
                    score=0.0,
                    vector=np.array(point.vector) if include_vectors and point.vector else None,
                    payload=point.payload
                ))

            return results

        except Exception as e:
            logger.error(f"Failed to get vectors: {e}")
            return []

    async def update_vector(
        self,
        collection_name: str,
        vector_id: str,
        vector: np.ndarray | None = None,
        payload: dict[str, Any] | None = None
    ) -> bool:
        """Update a vector and/or its payload"""
        try:
            self._ensure_client()
            if vector is not None:
                # Update vector
                point = PointStruct(
                    id=vector_id,
                    vector=vector.tolist(),
                    payload=payload if payload is not None else {}
                )
                result = await self._async_wrapper(
                    self.client.upsert,
                    collection_name=collection_name,
                    points=[point]
                )
                return result.status == UpdateStatus.COMPLETED

            elif payload is not None:
                # Update only payload
                result = await self._async_wrapper(
                    self.client.set_payload,
                    collection_name=collection_name,
                    payload=payload,
                    points=[vector_id]
                )
                return result.status == UpdateStatus.COMPLETED

            return True  # Nothing to update

        except Exception as e:
            logger.error(f"Failed to update vector {vector_id}: {e}")
            return False

    async def delete_vector(
        self,
        collection_name: str,
        vector_id: str
    ) -> bool:
        """Delete a vector from Qdrant"""
        try:
            self._ensure_client()
            result = await self._async_wrapper(
                self.client.delete,
                collection_name=collection_name,
                points_selector=[vector_id]
            )
            return result.status == UpdateStatus.COMPLETED

        except Exception as e:
            logger.error(f"Failed to delete vector {vector_id}: {e}")
            return False

    async def delete_vectors(
        self,
        collection_name: str,
        vector_ids: list[str]
    ) -> tuple[int, list[str]]:
        """Delete multiple vectors"""
        try:
            self._ensure_client()
            if not vector_ids:
                return 0, []
            # wait=True: purge marks a pattern 'purged' only after this returns,
            # so the delete must be applied, not merely accepted.
            result = await self._async_wrapper(
                self.client.delete,
                collection_name=collection_name,
                points_selector=vector_ids,
                wait=True
            )

            if result.status == UpdateStatus.COMPLETED:
                return len(vector_ids), []
            else:
                return 0, vector_ids  # Conservative: assume all failed

        except Exception as e:
            logger.error(f"Failed to delete {len(vector_ids)} vectors: {e}")
            return 0, vector_ids

    async def delete_all_vectors(self, collection_name: str) -> bool:
        """Delete every point in a collection, keeping the collection itself.

        The collection is kept on purpose: every uvicorn worker caches that it
        exists, so dropping it would fail the other workers' next upsert. An
        empty filter matches every point. A collection that does not exist has
        nothing to delete, so that counts as success.
        """
        try:
            self._ensure_client()
            if not await self.collection_exists(collection_name, strict=True):
                return True
            result = await self._async_wrapper(
                self.client.delete,
                collection_name=collection_name,
                points_selector=FilterSelector(filter=Filter()),
                wait=True
            )
            return result.status == UpdateStatus.COMPLETED
        except Exception as e:
            logger.error(f"Failed to delete all vectors from '{collection_name}': {e}")
            return False

    async def search(
        self,
        collection_name: str,
        query_vector: np.ndarray,
        limit: int = 10,
        filter: dict[str, Any] | None = None,
        include_vectors: bool = False,
        **kwargs
    ) -> list[VectorSearchResult]:
        """Search for similar vectors.

        A collection that does not exist holds nothing, so the answer is empty:
        the node has learned no vector yet.

        Raises:
            StorageError: Qdrant could not answer. Never an empty result: the
                neighbours name symbols in the observed event, so an event
                observed during an outage would differ from the same event
                observed outside it.
        """
        try:
            self._ensure_client()
            # Build Qdrant filter from dict
            qdrant_filter = None
            if filter:
                # Simple filter conversion - extend as needed
                conditions = []
                for key, value in filter.items():
                    conditions.append(FieldCondition(
                        key=key,
                        match={"value": value}
                    ))
                if conditions:
                    qdrant_filter = Filter(must=conditions)

            # Perform search
            results = await self._async_wrapper(
                self.client.search,
                collection_name=collection_name,
                query_vector=query_vector.tolist(),
                limit=limit,
                query_filter=qdrant_filter,
                with_vectors=include_vectors,
                # Every field, or only the ones named: a point also holds its
                # vector's exact values, which a caller after names must not
                # wait for.
                with_payload=kwargs.get('payload_fields') or True,
                score_threshold=kwargs.get('score_threshold')
            )

            # Convert to our format
            search_results = []
            for point in results:
                search_results.append(VectorSearchResult(
                    id=str(point.id),
                    score=point.score,
                    vector=np.array(point.vector) if include_vectors and point.vector else None,
                    payload=point.payload
                ))

            return search_results

        except Exception as e:
            if getattr(e, 'status_code', None) == 404:
                return []
            from kato.exceptions import StorageError

            logger.error(f"Search in {collection_name} failed: {type(e).__name__}: {e}")
            raise StorageError(
                storage_type="qdrant", operation="search_vectors", resource_id=collection_name,
                message=f"Qdrant could not search collection {collection_name}: {e}",
            ) from e

    async def batch_search(
        self,
        collection_name: str,
        query_vectors: np.ndarray,
        limit: int = 10,
        filter: dict[str, Any] | None = None,
        include_vectors: bool = False,
        **kwargs
    ) -> list[list[VectorSearchResult]]:
        """Batch search for multiple query vectors"""
        try:
            self._ensure_client()
            # Build search requests
            requests = []
            qdrant_filter = None

            if filter:
                conditions = []
                for key, value in filter.items():
                    conditions.append(FieldCondition(
                        key=key,
                        match={"value": value}
                    ))
                if conditions:
                    qdrant_filter = Filter(must=conditions)

            for query_vector in query_vectors:
                requests.append(SearchRequest(
                    vector=query_vector.tolist(),
                    limit=limit,
                    filter=qdrant_filter,
                    with_vector=include_vectors,
                    with_payload=True,
                    score_threshold=kwargs.get('score_threshold')
                ))

            # Perform batch search
            batch_results = await self._async_wrapper(
                self.client.search_batch,
                collection_name=collection_name,
                requests=requests
            )

            # Convert results
            all_results = []
            for results in batch_results:
                query_results = []
                for point in results:
                    query_results.append(VectorSearchResult(
                        id=str(point.id),
                        score=point.score,
                        vector=np.array(point.vector) if include_vectors and point.vector else None,
                        payload=point.payload
                    ))
                all_results.append(query_results)

            return all_results

        except Exception as e:
            logger.error(f"Batch search failed: {e}")
            return [[] for _ in range(len(query_vectors))]

    async def count_vectors(
        self,
        collection_name: str,
        filter: dict[str, Any] | None = None
    ) -> int:
        """Count vectors in a collection"""
        try:
            self._ensure_client()
            if filter:
                # Count with filter using scroll
                conditions = []
                for key, value in filter.items():
                    conditions.append(FieldCondition(
                        key=key,
                        match={"value": value}
                    ))
                qdrant_filter = Filter(must=conditions) if conditions else None

                # Use scroll to count filtered results
                count = 0
                offset = None
                while True:
                    records, offset = await self._async_wrapper(
                        self.client.scroll,
                        collection_name=collection_name,
                        scroll_filter=qdrant_filter,
                        limit=1000,
                        offset=offset,
                        with_vectors=False,
                        with_payload=False
                    )
                    count += len(records)
                    if offset is None:
                        break

                return count
            else:
                # Get collection info for total count
                info = await self._async_wrapper(
                    self.client.get_collection,
                    collection_name=collection_name
                )
                return info.vectors_count

        except Exception as e:
            logger.error(f"Failed to count vectors: {e}")
            return 0

    async def get_collection_info(
        self,
        collection_name: str
    ) -> dict[str, Any]:
        """Get information about a collection"""
        try:
            self._ensure_client()
            info = await self._async_wrapper(
                self.client.get_collection,
                collection_name=collection_name
            )

            return {
                'name': collection_name,
                'vector_dim': info.config.params.vectors.size,
                'distance': str(info.config.params.vectors.distance),
                'vectors_count': info.vectors_count,
                'indexed_vectors_count': info.indexed_vectors_count,
                'points_count': info.points_count,
                'segments_count': info.segments_count,
                'status': info.status,
                'optimizer_status': info.optimizer_status,
                'config': info.config.dict() if hasattr(info.config, 'dict') else str(info.config)
            }

        except Exception as e:
            logger.error(f"Failed to get collection info: {e}")
            return {}

    async def list_collections(self) -> list[str]:
        """List all collections"""
        try:
            self._ensure_client()
            collections = await self._async_wrapper(self.client.get_collections)
            return [c.name for c in collections.collections]
        except Exception as e:
            logger.error(f"Failed to list collections: {e}")
            return []

    async def optimize_collection(
        self,
        collection_name: str,
        **kwargs
    ) -> bool:
        """Optimize a collection for better performance"""
        try:
            self._ensure_client()
            # Update collection parameters if provided
            if kwargs:
                await self._async_wrapper(
                    self.client.update_collection,
                    collection_name=collection_name,
                    optimizer_config=OptimizersConfigDiff(**kwargs)
                )

            # Trigger optimization
            # Note: Qdrant optimizes automatically, but we can force it
            info = await self._async_wrapper(
                self.client.get_collection,
                collection_name=collection_name
            )

            logger.info(f"Collection '{collection_name}' optimization status: {info.optimizer_status}")
            return True

        except Exception as e:
            logger.error(f"Failed to optimize collection: {e}")
            return False

    # Strict reads: what the vector endpoints answer from. A store that cannot
    # answer raises StorageError (503) here; the reads above log it and return
    # "nothing", which a client could not tell from an empty node.

    async def _read(self, operation: str, collection_name: str, func_name: str, absent: Any, **kwargs) -> Any:
        """One Qdrant read of a collection; `absent` when there is no collection
        (a node that has learned no vector has none)."""
        try:
            self._ensure_client()
            return await self._async_wrapper(
                getattr(self.client, func_name), collection_name=collection_name, **kwargs)
        except Exception as e:
            if getattr(e, 'status_code', None) == 404:
                return absent
            from kato.exceptions import StorageError

            logger.error(f"Qdrant could not {operation} in {collection_name}: {type(e).__name__}: {e}")
            raise StorageError(
                storage_type="qdrant", operation=operation, resource_id=collection_name,
                message=f"Qdrant could not {operation} in collection {collection_name}: {e}",
            ) from e

    @staticmethod
    def _result(point, score: float = 0.0) -> VectorSearchResult:
        vector = getattr(point, 'vector', None)
        return VectorSearchResult(
            id=str(point.id), score=score,
            vector=np.array(vector) if vector is not None else None, payload=point.payload)

    async def read_dimension(self, collection_name: str) -> int | None:
        """The collection's vector dimension; None without a collection."""
        info = await self._read("read_dimension", collection_name, 'get_collection', None)
        return None if info is None else int(info.config.params.vectors.size)

    async def read_count(self, collection_name: str) -> int:
        """The exact number of points in the collection.

        Counted by Qdrant (`exact`): a collection's `points_count` is an
        estimate, and current servers no longer answer `vectors_count`.
        """
        counted = await self._read("count_vectors", collection_name, 'count', None, exact=True)
        return 0 if counted is None else int(counted.count)

    async def read_points(
        self, collection_name: str, ids: list[str], *,
        with_vectors: bool = True, payload_fields: list[str] | None = None,
    ) -> list[VectorSearchResult]:
        """The points among `ids` that exist."""
        points = await self._read(
            "read_vectors", collection_name, 'retrieve', [], ids=ids,
            with_vectors=with_vectors, with_payload=payload_fields or True)
        return [self._result(point) for point in points]

    async def read_page(
        self, collection_name: str, *, limit: int, offset: str | None = None,
        with_vectors: bool = False, payload_fields: list[str] | None = None,
    ) -> tuple[list[VectorSearchResult], str | None]:
        """One page of points in ascending point-ID order, and the next page's
        first ID (None on the last page)."""
        points, following = await self._read(
            "list_vectors", collection_name, 'scroll', ([], None), limit=limit, offset=offset,
            with_vectors=with_vectors, with_payload=payload_fields or True)
        return [self._result(point) for point in points], None if following is None else str(following)

    async def read_nearest(
        self, collection_name: str, query_vector: np.ndarray, *, limit: int,
        score_threshold: float | None = None, exact: bool = False,
        with_vectors: bool = False, payload_fields: list[str] | None = None,
    ) -> list[VectorSearchResult]:
        """The nearest points, nearest first. `score_threshold` leaves out
        scores at or beyond it; `exact` compares with every point instead of
        letting Qdrant answer from its approximate index."""
        points = await self._read(
            "search_vectors", collection_name, 'search', [],
            query_vector=np.asarray(query_vector).tolist(), limit=limit, score_threshold=score_threshold,
            search_params=SearchParams(exact=True) if exact else None,
            with_vectors=with_vectors, with_payload=payload_fields or True)
        return [self._result(point, score=point.score) for point in points]

    # Helper methods
    async def _async_wrapper(self, func, *args, **kwargs):
        """Wrap synchronous Qdrant client calls for async compatibility"""
        import functools
        loop = asyncio.get_event_loop()
        # run_in_executor doesn't support kwargs, so we use partial
        op = getattr(func, '__name__', 'call')
        if kwargs:
            func = functools.partial(func, **kwargs)
        # Timed inside the thread, so the executor's queueing is not counted
        # as Qdrant's time (kato/monitoring).
        call = functools.partial(timed_call, 'qdrant', 'vectors', op, func, _answered=qdrant_answered)
        return await loop.run_in_executor(None, call, *args)
