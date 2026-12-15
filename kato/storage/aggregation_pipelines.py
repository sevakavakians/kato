"""
The node's symbol table, cached per process.

Loaded from Redis (RedisWriter.get_all_symbols_batch: two HGETALLs over the
node's vocabulary) and validated against the node's stats version, so every
worker process reloads it when any of them changes the statistics.
"""

import logging
from typing import Any

from kato.monitoring import recorder

logger = logging.getLogger(__name__)


class OptimizedQueryManager:
    """Holds this process's copy of a node's symbol table."""

    def __init__(self, superkb):
        self.superkb = superkb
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
        self._invalidated = True
        recorder.inc('cache', ('symbol_table', 'invalidate'))

    def _load_symbol_table(self) -> dict[str, dict[str, Any]]:
        """{name: {'name', 'frequency', 'pattern_member_frequency'}} from Redis."""
        return self.superkb.redis_writer.get_all_symbols_batch()

    def get_all_symbols_optimized(self, stats_version: int | None = None) -> dict[str, dict[str, Any]]:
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
            stats_version: Current stats version for this kb_id, if known

        Returns: Dict mapping symbol names to symbol documents
        """
        version_matches = (stats_version is None
                           or stats_version == self._cached_stats_version)
        if self._cache_valid and self._symbol_cache and version_matches:
            logger.debug("Returning cached symbol table (%d symbols, version %s)",
                         len(self._symbol_cache), self._cached_stats_version)
            recorder.inc('cache', ('symbol_table', 'hit'))
            return self._symbol_cache

        # Why it reloads: another worker moved the stats version, this worker
        # invalidated it (a learn, a clear, /cache/invalidate), or it was cold.
        if self._cache_valid and not version_matches:
            reason = 'reload_version'
        elif getattr(self, '_invalidated', False):
            reason = 'reload_invalidated'
        else:
            reason = 'reload_cold'
        recorder.inc('cache', ('symbol_table', reason))
        self._invalidated = False

        if not version_matches:
            logger.debug("Symbol table changed elsewhere (version %s -> %s), reloading",
                         self._cached_stats_version, stats_version)

        self._symbol_cache = self._load_symbol_table()
        self._cache_valid = True
        self._cached_stats_version = stats_version
        logger.debug("Loaded and cached %d symbols at version %s",
                     len(self._symbol_cache), stats_version)
        return self._symbol_cache
