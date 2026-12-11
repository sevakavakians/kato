"""
Optimized Aggregation Pipelines for KATO Pattern Processing

These pipelines provide server-side aggregations for pattern queries,
used through the duck-typed collection interfaces from knowledge_base.py.
"""

import logging
from typing import Any, Optional
from typing import Any as Collection  # Was pymongo.Collection; now duck-typed interface from knowledge_base.py

logger = logging.getLogger(__name__)


class AggregationPipelines:
    """Server-side aggregations over the symbol collection."""

    @staticmethod
    def get_all_symbols_optimized(collection: Collection) -> dict[str, dict[str, Any]]:
        """
        Get all symbols with optimized server-side processing.

        Replaces: collection.find({}, {'_id': False})
        Performance gain: 20-30% reduction in data transfer
        """
        pipeline = [
            {"$project": {
                "_id": 0,
                "name": 1,
                "frequency": {"$ifNull": ["$frequency", 0]},
                "pattern_member_frequency": {"$ifNull": ["$pattern_member_frequency", 0]}
            }},
            # Sort by frequency for better cache performance
            {"$sort": {"frequency": -1}}
        ]

        results = {}
        for doc in collection.aggregate(pipeline, allowDiskUse=True):
            results[doc["name"]] = doc

        return results


class OptimizedQueryManager:
    """Manager class for coordinating optimized queries."""

    def __init__(self, superkb):
        self.superkb = superkb
        self.pipelines = AggregationPipelines()
        self._symbol_cache = {}
        self._cache_valid = False
        # stats version the cached symbol table was built from; see
        # get_all_symbols_optimized.
        self._cached_stats_version = None

    def invalidate_caches(self):
        """Invalidate internal caches when data changes."""
        self._symbol_cache = {}
        self._cache_valid = False
        self._cached_stats_version = None

    def get_all_symbols_optimized(self, collection: Collection,
                                  stats_version: Optional[int] = None) -> dict[str, dict[str, Any]]:
        """
        Get all symbols, cached per process and validated against `stats_version`.

        Loading the table costs two HGETALLs over the node's whole vocabulary, so
        it is memoised. Local invalidation (invalidate_caches(), called when this
        process learns) is not sufficient on its own: KATO runs several uvicorn
        worker processes against one Redis, each with its own cache, and a worker
        that did not serve the learn never learns that the data moved. It then
        keeps answering from stale symbol statistics, so every metric derived
        from them -- confluence, normalized_entropy, global_normalized_entropy,
        itfdf_similarity -- comes back with a different value depending on which
        worker took the request. Measured before this check: confluence 0.49 on
        one worker against 0.20 on another, for the same query on the same data.

        `stats_version` is the counter every writer bumps (see
        RedisWriter.get_global_metadata, which returns it in the MGET it was
        already doing). When it differs from the version the cache was built at,
        the cache is stale no matter which process invalidated what, and is
        reloaded. Passing None keeps the old local-only behaviour for callers
        that have no version to hand.

        Args:
            collection: Symbol collection to query (used on cache miss)
            stats_version: Current stats version for this kb_id, if known

        Returns: Dict mapping symbol names to symbol documents
        """
        version_matches = (stats_version is None
                           or stats_version == self._cached_stats_version)
        if self._cache_valid and self._symbol_cache and version_matches:
            logger.debug("Returning cached symbol table (%d symbols, version %s)",
                         len(self._symbol_cache), self._cached_stats_version)
            return self._symbol_cache

        if not version_matches:
            logger.debug("Symbol table changed elsewhere (version %s -> %s), reloading",
                         self._cached_stats_version, stats_version)

        self._symbol_cache = self.pipelines.get_all_symbols_optimized(collection)
        self._cache_valid = True
        self._cached_stats_version = stats_version
        logger.debug("Loaded and cached %d symbols at version %s",
                     len(self._symbol_cache), stats_version)
        return self._symbol_cache
