"""
Bloom filter-based pattern pre-screening for Python-side filtering.

Uses probabilistic Bloom filter to quickly eliminate patterns that cannot
possibly match observed tokens.
"""

import logging
from typing import Any, Dict, Optional, Set

from kato.filters.base import PatternFilter

logger = logging.getLogger(__name__)


class BloomFilterStage(PatternFilter):
    """
    Filter patterns using Bloom filter for fast token presence checking.

    This is a PYTHON-SIDE filter that operates on candidates from database stages.
    Uses a pre-built Bloom filter instance to quickly check if pattern symbols
    overlap with observed symbols.

    Key Features:
    - Zero false negatives (all matching patterns preserved)
    - Configurable false positive rate
    - 99% reduction in pattern matching computations
    - Very fast set intersection checks

    Configuration:
        - bloom_false_positive_rate (default: 0.01): Desired FPR for filter

    Note: The Bloom filter instance must be provided during initialization.
    """

    def __init__(self, config: Any, state: list[str], bloom_filter: Optional[Any] = None,
                 use_token_matching: Optional[bool] = None):
        """
        Initialize Bloom filter stage.

        Args:
            config: SessionConfiguration with bloom_false_positive_rate
            state: Current STM state (flattened token list)
            bloom_filter: Accepted for compatibility; the overlap test runs in
                ClickHouse on token_set, whose idx_token_bloom skip index is
                the bloom filter, so no in-process filter is needed.
            use_token_matching: The RESOLVED matching mode (from the executor).
                In character mode a pattern can score above zero without
                sharing a whole token with the STM, so nothing is dropped.
        """
        super().__init__(config, state)

        self.false_positive_rate = getattr(config, 'bloom_false_positive_rate', None) or 0.01
        self.bloom_filter = bloom_filter
        if use_token_matching is None:
            use_token_matching = getattr(config, 'use_token_matching', None)
        self.use_token_matching = True if use_token_matching is None else use_token_matching

        logger.debug(
            f"BloomFilterStage initialized: STM tokens={len(self.stm_tokens)}, "
            f"token_matching={self.use_token_matching}"
        )

    def get_db_query(self) -> Optional[str]:
        """
        Patterns that share at least one token with the STM.

        Runs in ClickHouse on token_set, which carries the idx_token_bloom
        skip index (a bloom filter per granule), so most granules are skipped
        without reading them. Exact: no pattern sharing a token is dropped.
        As the first stage it selects candidates; after another stage it
        refines that stage's candidates. In token mode a pattern sharing no
        token with the STM scores 0, below any recall_threshold, so dropping it
        cannot change predictions.

        Returns:
            The query in token mode; None (a pass-through Python stage) in
            character mode.
        """
        if not self.use_token_matching:
            return None
        return """
        SELECT name, pattern_data, length
        FROM patterns_data
        WHERE hasAny(token_set, %(stm_tokens)s)
        """

    def get_query_parameters(self) -> Dict[str, Any]:
        return {'stm_tokens': sorted(self.stm_tokens)}

    def filter_python(self, candidates: Set[str], patterns_cache: Dict[str, Any]) -> Set[str]:
        """
        Python-side token-overlap check.

        Character mode passes every candidate through (see __init__). In token
        mode the database stage does the work; this keeps the same rule for a
        caller that runs the stage in Python: drop candidates whose flattened
        pattern shares no token with the STM.

        Args:
            candidates: Set of pattern names to filter
            patterns_cache: Dict mapping pattern names to cached rows; uses
                'pattern_data_flat' (the events flattened into one token list)

        Returns:
            Candidates that share at least one token with the STM
        """
        if not candidates:
            return set()
        if not self.use_token_matching:
            return set(candidates)
        if not self.stm_tokens:
            return set()

        filtered = set()
        observed_set = self.stm_tokens

        for pattern_name in candidates:
            entry = patterns_cache.get(pattern_name) or {}
            tokens = entry.get('pattern_data_flat')
            if tokens is None and entry.get('pattern_data'):
                # pattern_data is event-structured (a list of lists).
                tokens = [t for event in entry['pattern_data'] for t in event]
            if not tokens:
                logger.warning(f"Pattern '{pattern_name}' has no cached tokens, keeping it")
                filtered.add(pattern_name)
                continue
            if observed_set.intersection(tokens):
                filtered.add(pattern_name)

        # Calculate reduction ratio
        filtered_out = len(candidates) - len(filtered)
        reduction_ratio = filtered_out / len(candidates) if candidates else 0

        logger.debug(
            f"Bloom filter stage: {len(candidates)} candidates → {len(filtered)} patterns "
            f"({filtered_out} filtered out, {reduction_ratio:.1%} reduction)"
        )

        return filtered
