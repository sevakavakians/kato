"""
Pattern search with fast pattern matching algorithms.
Provides ~300x performance improvements using optimized algorithms.
"""

import asyncio
import concurrent.futures
import logging
import multiprocessing
from itertools import chain
from operator import itemgetter
from os import environ
from queue import Queue
from typing import Any, Optional

# Import original components for compatibility
from kato import resolve_log_level
from kato.informatics import extractor as difflib
from kato.representations.prediction import Prediction

from ..storage.pattern_cache import PatternCache, get_cache_manager
from .bloom_filter import get_pattern_bloom_filter

# Import new optimized components

# Import filter pipeline for ClickHouse/Redis hybrid architecture (REQUIRED)
try:
    from ..filters import FilterPipelineExecutor
    FILTER_PIPELINE_AVAILABLE = True
except ImportError:
    FILTER_PIPELINE_AVAILABLE = False
    logging.error("Filter pipeline not available - KATO requires ClickHouse/Redis hybrid architecture")

# RapidFuzz for fast string matching (5-10x speedup)
try:
    from rapidfuzz import fuzz, process
    from rapidfuzz.distance import LCSseq
    RAPIDFUZZ_AVAILABLE = True
except ImportError:
    RAPIDFUZZ_AVAILABLE = False
    logging.warning("⚠️  RapidFuzz not installed! Performance will be significantly degraded.")
    logging.warning("   Install with: pip install rapidfuzz>=3.0.0")
    logging.warning("   Falling back to slower difflib implementation.")

logger = logging.getLogger('kato.searches.pattern_search')
logger.setLevel(resolve_log_level(environ.get('LOG_LEVEL', 'INFO')))


def _lcs_ratio_scorer(s1: list, s2: list, **kwargs) -> float:
    """
    Token-level prefilter score: 2 * LCS / (P + L), scaled to 0-100.

    Not the reported similarity. difflib's matching blocks, which
    extract_prediction_info uses for the similarity and every other field,
    form a common subsequence, so their total is never above the LCS: this
    score is an upper bound on difflib's ratio and can be higher (difflib
    takes the longest block first and can miss the LCS). Used to discard
    candidates that cannot reach the threshold, before the difflib pass.

    Args:
        s1: First sequence (list of tokens) - state from query
        s2: Second sequence (list of tokens) - pattern from choices
        **kwargs: Additional arguments (ignored, for compatibility)

    Returns:
        Similarity score in 0-100 range (for RapidFuzz process.extract)

    Note:
        Arguments are swapped to (s2, s1) to match extract_prediction_info ordering.
        process.extract calls this with (state, pattern) but we need (pattern, state)
        for consistency with extract_prediction_info.
    """
    if RAPIDFUZZ_AVAILABLE:
        # Swap arguments to match extract_prediction_info: (pattern, state)
        # s1 = state (from query), s2 = pattern (from choices)
        lcs_matches = LCSseq.similarity(s2, s1)  # pattern, state
        total = len(s1) + len(s2)
        # difflib formula: 2 * M / T, scaled to 0-100
        return (2.0 * lcs_matches / total * 100.0) if total > 0 else 0.0
    else:
        # Fallback to difflib - also swap for consistency
        matcher = difflib.SequenceMatcher(None, s2, s1)  # pattern, state
        return matcher.ratio() * 100.0


# Candidate count above which matching is fanned out to a ProcessPoolExecutor
# instead of a ThreadPoolExecutor. Disabled by default (0), because measurement
# says the process pool is a pessimisation, not an optimisation:
#
#   6000 patterns, 6000 candidates, identical corpus and configuration --
#     ProcessPool engaged (old default of 500):  3378 ms median
#     ProcessPool disabled (ThreadPool only):    1231 ms median
#   Prediction payloads were byte-identical between the two runs.
#
# The premise was that a process pool bypasses the GIL for the matching loop,
# but a fresh pool is built and torn down on every request -- up to four
# interpreters started, plus pickling each batch of pattern data across the
# boundary -- and RapidFuzz already releases the GIL, so the thread pool was
# getting real parallelism anyway.
#
# Kept as a tunable rather than deleted: set PROCESS_POOL_CANDIDATE_THRESHOLD to
# a positive candidate count to re-enable it for a workload where the per-
# candidate work is heavy enough to repay the setup cost. 0 disables it.
PROCESS_POOL_CANDIDATE_THRESHOLD = int(environ.get('PROCESS_POOL_CANDIDATE_THRESHOLD', '0'))

# Pattern names per metadata lookup. They are expanded into the statement text
# as an IN list (~42 bytes each quoted), and ClickHouse rejects a statement over
# max_query_size (262144 bytes by default).
METADATA_CHUNK_SIZE = 500


async def run_in_thread(func, *args):
    """Run blocking ``func(*args)`` on a thread; return only once the thread is done.

    Unlike a bare asyncio.to_thread, a cancelled caller still waits for the
    thread before the cancellation propagates. A thread cannot be stopped, and a
    prediction's thread works on its session's PatternSearcher: were the
    cancellation to return at once, the caller's cleanup and the session's next
    request could reach that searcher while the old thread is still using it.
    """
    future = asyncio.ensure_future(asyncio.to_thread(func, *args))
    try:
        return await asyncio.shield(future)
    except asyncio.CancelledError:
        while not future.done():
            try:
                await asyncio.wait({future})
            except asyncio.CancelledError:
                pass
        if not future.cancelled():
            future.exception()  # retrieved, so it is not reported as never retrieved
        raise


def _match_batch(state, items, recall_threshold, use_token_matching, use_fast_matching,
                 fuzzy_token_threshold, weights, extractor):
    """Match one batch of candidates against the state. The only matcher.

    Every pool -- the thread pool, and the process pool through
    _process_batch_worker -- runs this, so the threshold, the scorer and the
    hand-off to extract_prediction_info exist once.

    Args:
        state: Current state sequence (flattened STM).
        items: (pattern_id, flattened pattern sequence) pairs.
        recall_threshold: Keep a pattern when similarity >= this.
        use_token_matching: Token-level scoring (LCS prefilter, then difflib's
            ratio over the matching blocks) or character-level (fuzz.ratio).
        use_fast_matching: RapidFuzz when installed; difflib otherwise.
        fuzzy_token_threshold: Fuzzy token matching threshold (0.0 = off).
        weights: Affinity weights for weighted_similarity, or None.
        extractor: InformationExtractor built with the same settings.

    Returns:
        One result tuple per match: (pattern_id, pattern, matching_intersection,
        past, present, missing, extras, similarity, number_of_blocks,
        anomalies, weighted_similarity, alignment).
    """
    def row(pattern_id, info):
        # info is extract_prediction_info's tuple; its first item is the pattern.
        return (pattern_id, *info)

    results = []
    if not items:
        return results

    if use_fast_matching and RAPIDFUZZ_AVAILABLE:
        sequences = dict(items)
        if use_token_matching:
            choices = sequences
            scorer = _lcs_ratio_scorer
            query = state
        else:
            choices = {pid: ' '.join(seq) for pid, seq in items}
            scorer = fuzz.ratio
            query = ' '.join(state)

        # RapidFuzz's score_cutoff is a strict >, KATO's threshold is >=; the
        # epsilon returns matches that sit exactly on the threshold, and
        # absorbs the rounding of the 0-100 score.
        score_cutoff = recall_threshold * 100 - 1e-6
        matches = process.extract(query, choices, scorer=scorer,
                                  score_cutoff=score_cutoff, limit=None)
        for _choice, score, pattern_id in matches:
            if use_token_matching:
                # The LCS score is only a prefilter (it is never below
                # difflib's ratio). Not re-checked here: score / 100 can sit a
                # bit below a threshold such as 2/3 that difflib's ratio
                # meets. extract_prediction_info computes the similarity from
                # its matching blocks and applies the threshold to that.
                info = extractor.extract_prediction_info(
                    sequences[pattern_id], state, recall_threshold, fuzzy_token_threshold,
                    weights=weights)
            else:
                similarity = score / 100.0
                if similarity < recall_threshold:
                    continue
                # Pass the score along so fuzz.ratio is not recomputed.
                info = extractor.extract_prediction_info(
                    sequences[pattern_id], state, recall_threshold, fuzzy_token_threshold,
                    precomputed_similarity=similarity, weights=weights)
            if info:
                results.append(row(pattern_id, info))
    else:
        for pattern_id, sequence in items:
            info = extractor.extract_prediction_info(
                sequence, state, recall_threshold, fuzzy_token_threshold, weights=weights)
            if info and info[6] >= recall_threshold:
                results.append(row(pattern_id, info))

    return results


def _process_batch_worker(state, items, recall_threshold, use_token_matching, use_fast_matching,
                          fuzzy_token_threshold, weights):
    """_match_batch for a ProcessPoolExecutor.

    Module-level so it pickles. Builds its own InformationExtractor, because
    the searcher's cannot cross the process boundary.
    """
    extractor = InformationExtractor(use_fast_matcher=use_fast_matching,
                                     use_token_matching=use_token_matching)
    return _match_batch(state, items, recall_threshold, use_token_matching, use_fast_matching,
                        fuzzy_token_threshold, weights, extractor)


def _collect_batch_results(futures):
    """Gather every batch's matches, or raise the first batch's error.

    A batch that raises fails the whole request. Logging it and carrying on
    would return a successful response that silently lacks that batch's
    patterns, and since every pool runs the one _match_batch, a bug there
    would do so on every request. The batches not yet started are cancelled
    so the executor does not run them for a request that has already failed.
    """
    results = []
    try:
        for future in concurrent.futures.as_completed(futures):
            results.extend(future.result())
    except BaseException:
        for future in futures:
            future.cancel()
        raise
    return results


class InformationExtractor:
    """
    Optimized information extraction using fast matching algorithms.

    Maintains exact same output format as original for compatibility.
    Uses RapidFuzz when available for ~10x faster similarity calculations.

    Attributes:
        use_fast_matcher: Whether to use optimized matching algorithms.
        use_token_matching: Whether to use token-level (vs character-level) matching.
    """

    def __init__(self, use_fast_matcher: bool = True, use_token_matching: bool = False) -> None:
        """
        Initialize optimized extractor.

        Args:
            use_fast_matcher: Use fast matching algorithms for better performance.
            use_token_matching: True: similarity is difflib's ratio over the
                              same matching blocks as every other field (the
                              LCS is only a prefilter). False: similarity is
                              fuzz.ratio on the joined strings, a character
                              metric, while the fields stay token-level.
        """
        self.use_fast_matcher = use_fast_matcher
        self.use_token_matching = use_token_matching

    def _fuzzy_match_tokens(self, token1: str, token2: str) -> float:
        """
        Calculate fuzzy similarity between two tokens using RapidFuzz.

        Args:
            token1: First token
            token2: Second token

        Returns:
            Similarity score (0.0-1.0)
        """
        # Handle None or empty inputs
        if token1 is None or token2 is None:
            return 0.0

        if token1 == token2:
            return 1.0

        if RAPIDFUZZ_AVAILABLE:
            try:
                ratio = fuzz.ratio(token1, token2)
                if ratio is None:
                    return 0.0
                return ratio / 100.0
            except Exception:
                return 0.0
        else:
            # Fallback to difflib
            try:
                import difflib as difflib_module
                ratio = difflib_module.SequenceMatcher(None, token1, token2).ratio()
                return ratio if ratio is not None else 0.0
            except Exception:
                return 0.0

    def extract_prediction_info(self, pattern: list[str], state: list[str],
                               cutoff: float, fuzzy_token_threshold: float = 0.0,
                               precomputed_similarity: float = None,
                               weights: dict[str, float] = None) -> Optional[tuple[list[str], list[str], list[str], list[str], list[str], list[str], float, int, list[dict], float]]:
        """
        Extract prediction information using optimized algorithms.

        Args:
            pattern: Pattern data as list of symbols.
            state: Current state sequence to match against.
            cutoff: Similarity threshold (0.0 to 1.0).
            fuzzy_token_threshold: Fuzzy token matching threshold (0.0-1.0, 0.0=disabled).
            precomputed_similarity: Character mode only: the fuzz.ratio score
                RapidFuzz already computed in a batch, used instead of
                recomputing it. Ignored in token mode, where the similarity
                always comes from the matching blocks.
            weights: Optional dict mapping symbol -> weight for affinity-weighted similarity.
                When provided, weighted_similarity is computed using these weights.
                When None, weighted_similarity is returned as None.

        Returns:
            Tuple containing:
                - pattern: Original pattern data
                - matching_intersection: Symbols that matched (exact + fuzzy)
                - past: Pattern elements before first match
                - present: Pattern elements in matching region
                - missing: Pattern elements not found in state
                - extras: State elements not in pattern
                - similarity: Calculated similarity ratio (unweighted)
                - number_of_blocks: Number of matching blocks
                - anomalies: List of fuzzy matches with similarity scores
                - weighted_similarity: Affinity-weighted similarity (None if weights not provided)
            Returns None if similarity is below cutoff.
        """
        # Defensive: ensure parameters are never None
        if cutoff is None:
            logger.error("CRITICAL: cutoff is None in extract_prediction_info! Using default 0.1")
            cutoff = 0.1
        if fuzzy_token_threshold is None:
            fuzzy_token_threshold = 0.0

        if self.use_token_matching:
            # Token level: similarity is difflib's ratio over the same matching
            # blocks that every other field is built from (set below, once the
            # blocks exist), so it always agrees with `matches`.
            #
            # The LCS is only a prefilter. difflib's blocks are a common
            # subsequence, so their total M is never above the LCS, and
            # 2*LCS/T < cutoff implies 2*M/T < cutoff (same float operations,
            # larger numerator). It rejects without the pure-Python difflib
            # pass and never rejects a pattern difflib would keep.
            # precomputed_similarity is not used here: a caller's score is LCS-
            # based and would disagree with the blocks.
            similarity = None
            if self.use_fast_matcher and RAPIDFUZZ_AVAILABLE:
                total = len(pattern) + len(state)
                if total and 2.0 * LCSseq.similarity(pattern, state) / total < cutoff:
                    return None
        elif precomputed_similarity is not None:
            similarity = precomputed_similarity
        elif self.use_fast_matcher and RAPIDFUZZ_AVAILABLE:
            # Character level: fuzz.ratio on the joined strings, a character
            # metric. The fields below still come from token-level blocks.
            pattern_str = ' '.join(pattern)
            state_str = ' '.join(state)
            similarity = fuzz.ratio(pattern_str, state_str) / 100.0
        else:
            # Without RapidFuzz (or with fast matching off) character mode
            # falls back to difflib's ratio over tokens.
            matcher = difflib.SequenceMatcher()
            matcher.set_seq1(pattern)
            matcher.set_seq2(state)
            similarity = matcher.ratio()

        if similarity is not None and similarity < cutoff:
            return None

        # Extract detailed match information with optional fuzzy matching
        anomalies = []  # NEW: Track fuzzy matches that aren't exact
        matching_intersection = []

        # Use fuzzy matching if enabled
        if fuzzy_token_threshold > 0.0:
            # Build fuzzy matching map: state_token -> (pattern_token, similarity)
            fuzzy_matches = {}

            if RAPIDFUZZ_AVAILABLE and pattern:
                # Use RapidFuzz batch API: O(n×m) in C instead of Python
                for state_token in state:
                    result = process.extractOne(
                        state_token, pattern,
                        scorer=fuzz.ratio,
                        score_cutoff=fuzzy_token_threshold * 100
                    )
                    if result:
                        best_match, score, _ = result
                        best_similarity = score / 100.0
                        fuzzy_matches[state_token] = (best_match, best_similarity)
                        matching_intersection.append(state_token)

                        # Track anomaly if not exact match
                        if state_token != best_match:
                            anomalies.append({
                                'observed': state_token,
                                'expected': best_match,
                                'similarity': best_similarity
                            })
            else:
                # Fallback to manual nested loop
                for state_token in state:
                    best_match = None
                    best_similarity = 0.0

                    for pattern_token in pattern:
                        token_similarity = self._fuzzy_match_tokens(state_token, pattern_token)
                        if token_similarity >= fuzzy_token_threshold and token_similarity > best_similarity:
                            best_match = pattern_token
                            best_similarity = token_similarity

                    if best_match:
                        fuzzy_matches[state_token] = (best_match, best_similarity)
                        matching_intersection.append(state_token)

                        # Track anomaly if not exact match
                        if state_token != best_match:
                            anomalies.append({
                                'observed': state_token,
                                'expected': best_match,
                                'similarity': best_similarity
                            })

            # Fuzzy-matched tokens have no exact positions, so no alignment is
            # emitted; Prediction falls back to symbol-based segmentation.
            alignment = None

            # Build a simple matcher for temporal region extraction
            # Use pattern positions of matched tokens
            matcher = difflib.SequenceMatcher()
            matcher.set_seq1(pattern)
            matcher.set_seq2(state)
            matching_blocks = matcher.get_matching_blocks()
            num_actual_blocks = len(matching_blocks) - 1

        else:
            # Original exact matching logic (backward compatible)
            matcher = difflib.SequenceMatcher()
            matcher.set_seq1(pattern)
            matcher.set_seq2(state)
            matching_blocks = matcher.get_matching_blocks()

            pattern_positions, state_positions = [], []
            for block in matching_blocks[:-1]:  # Skip terminator
                (i, j, n) = tuple(block)
                matching_intersection += state[j:j+n]
                pattern_positions.extend(range(i, i + n))
                state_positions.extend(range(j, j + n))
            alignment = (pattern_positions, state_positions)

            num_actual_blocks = len(matching_blocks) - 1

        if similarity is None:
            # Token level: the ratio of the blocks just computed (cached by
            # the matcher, so this is a sum, not a second alignment). Taken
            # before `matcher` is pointed at `present` below.
            similarity = matcher.ratio()
            if similarity < cutoff:
                return None

        # Extract temporal regions
        # matching_blocks includes a terminator at the end, so actual matches = len(matching_blocks) - 1
        if num_actual_blocks >= 2:
            # We have at least 2 actual matching blocks
            (i0, j0, n0) = tuple(matching_blocks[0])
            (i1, j1, n1) = tuple(matching_blocks[-2])  # Last actual match (before terminator)

            past = pattern[:i0]
            present = pattern[i0:i1+n1] if i1+n1 > i0 else pattern[i0:]
        elif num_actual_blocks == 1:
            # Only one matching block
            (i0, j0, n0) = tuple(matching_blocks[0])
            (i1, _, _) = (i0, j0, n0)  # Use same values for consistency

            past = pattern[:i0]
            present = pattern[i0:i0+n0]  # Just the matching portion
        else:
            # No matches - only valid for threshold 0.0
            if cutoff > 0.0:
                return None
            # For threshold 0.0, include even non-matching patterns
            past = []
            present = pattern  # Entire pattern is "present" when no matches

        number_of_blocks = num_actual_blocks

        # Extract missing and extras (respecting fuzzy matches)
        missing = []
        extras = []

        if fuzzy_token_threshold > 0.0:
            # Calculate missing: pattern tokens (in present) with no fuzzy match in state
            fuzzy_matches_map = {fuzzy_matches.get(st, (None, 0))[0]: st for st in state if st in fuzzy_matches}
            flattened_present = list(chain(*present)) if present and len(present) > 0 and isinstance(present[0], list) else present

            for pattern_token in flattened_present:
                if pattern_token not in fuzzy_matches_map:
                    missing.append(pattern_token)

            # Calculate extras: state tokens with no fuzzy match in pattern
            for state_token in state:
                if state_token not in fuzzy_matches:
                    extras.append(state_token)
        else:
            # Original exact matching for missing/extras
            if present:
                matcher.set_seq1(present)
                # seq2 already has the full state set from earlier
                diffs = list(matcher.compare())

                for diff in diffs:
                    if diff.startswith("- "):
                        missing.append(diff[2:])
                    elif diff.startswith("+ "):
                        extras.append(diff[2:])

        # Compute affinity-weighted similarity if weights provided
        weighted_similarity = None
        if weights:
            w_matched = sum(weights.get(t, 0.0) for t in matching_intersection)
            w_state = sum(weights.get(t, 0.0) for t in state)
            w_pattern = sum(weights.get(t, 0.0) for t in pattern)
            w_total = w_state + w_pattern
            weighted_similarity = (2.0 * w_matched / w_total) if w_total > 0 else None

        return (pattern, matching_intersection, past, present,
                missing, extras, similarity, number_of_blocks, anomalies,
                weighted_similarity, alignment)


class PatternSearcher:
    """
    Optimized pattern searcher using fast matching and indexing.

    Drop-in replacement for PatternSearcher with ~300x performance improvements.
    Uses ClickHouse/Redis hybrid architecture for pattern storage.

    Attributes:
        kb_id: Knowledge base identifier.
        patterns_cache: In-memory cache of patterns.
        patterns_count: Number of cached patterns.
        max_predictions: Maximum number of predictions to return.
        recall_threshold: Minimum similarity threshold for matches.
    """

    def __init__(self, **kwargs: Any) -> None:
        """
        Initialize optimized pattern searcher with ClickHouse/Redis hybrid architecture.

        Args:
            **kwargs: Configuration parameters including:
                - kb_id: Knowledge base identifier (REQUIRED)
                - max_predictions: Max predictions to return (REQUIRED)
                - recall_threshold: Minimum similarity threshold (REQUIRED)
                - session_config: SessionConfiguration for filter pipeline (REQUIRED)
                - clickhouse_client: ClickHouse client for hybrid architecture (REQUIRED)
                - redis_client: Redis client for metadata (REQUIRED)

        Raises:
            RuntimeError: If ClickHouse/Redis hybrid architecture is not available.
        """
        self.procs = multiprocessing.cpu_count()
        logger.info(f"PatternSearcher using {self.procs} CPUs")

        self.kb_id = kwargs["kb_id"]
        self.max_predictions = kwargs["max_predictions"]
        # Ensure recall_threshold is never None - defensive programming
        recall_threshold_value = kwargs.get("recall_threshold")
        if recall_threshold_value is None:
            logger.error("CRITICAL: recall_threshold is None in PatternSearcher initialization! Using default 0.1")
            recall_threshold_value = 0.1
        self.recall_threshold = float(recall_threshold_value)

        # ClickHouse/Redis hybrid architecture (REQUIRED)
        self.session_config = kwargs.get("session_config")
        self.clickhouse_client = kwargs.get("clickhouse_client")
        self.redis_client = kwargs.get("redis_client")
        self.filter_executor: Optional[FilterPipelineExecutor] = None
        self._metadata_router = None  # lazily built on first prediction batch

        # Validate hybrid architecture requirements
        if not FILTER_PIPELINE_AVAILABLE:
            raise RuntimeError(
                "ClickHouse/Redis hybrid architecture is REQUIRED. "
                "Filter pipeline not available - check imports."
            )

        if self.clickhouse_client is None:
            raise RuntimeError(
                "ClickHouse/Redis hybrid architecture is REQUIRED. "
                "clickhouse_client parameter is missing."
            )

        if self.session_config is None:
            raise RuntimeError(
                "ClickHouse/Redis hybrid architecture is REQUIRED. "
                "session_config parameter is missing."
            )

        # Hybrid architecture is now ALWAYS enabled
        self.use_hybrid_architecture = True
        logger.info("ClickHouse/Redis hybrid architecture ENABLED (required mode)")

        # Feature flags for optimization
        self.use_fast_matching = environ.get('KATO_USE_FAST_MATCHING', 'true').lower() == 'true'
        # Get use_token_matching from kwargs (fallback to environment variable for backward compatibility)
        self.use_token_matching = kwargs.get("use_token_matching",
                                            environ.get('KATO_USE_TOKEN_MATCHING', 'true').lower() == 'true')

        # Initialize Bloom filter for pattern pre-screening
        self.use_bloom_filter = environ.get('KATO_USE_BLOOM_FILTER', 'true').lower() == 'true'
        self.bloom_filter = get_pattern_bloom_filter() if self.use_bloom_filter else None

        # Note: OptimizedQueryManager removed - hybrid architecture uses FilterPipelineExecutor

        self.extractor = InformationExtractor(
            use_fast_matcher=self.use_fast_matching,
            use_token_matching=self.use_token_matching
        )

        # Pattern cache (in-memory fallback)
        self.patterns_cache = {}
        self.patterns_count = 0

        # String cache for RapidFuzz optimization
        # Cache joined pattern strings to avoid repeated string operations
        self._pattern_strings_cache = {}

        # Affinity weights for weighted similarity (set per-prediction cycle)
        self.affinity_weights: Optional[dict[str, float]] = None

        # Redis pattern cache
        self.redis_cache: Optional[PatternCache] = None
        self._cache_enabled = environ.get('KATO_USE_REDIS_CACHE', 'true').lower() == 'true'

        # Patterns are loaded lazily on-demand in causalBelief() when needed
        # This avoids unnecessary database queries during initialization

        # Initialize worker queues for parallel processing
        self.extractions_queue = Queue()
        self.predictions_queue = Queue()

        logger.info(f"PatternSearcher initialized: "
                   f"fast_matching={self.use_fast_matching}, "
                   f"token_matching={self.use_token_matching}, "
                   f"redis_cache={self._cache_enabled} "
                   f"(lazy pattern loading enabled)")

    async def initialize_redis_cache(self, session_id: Optional[str] = None) -> bool:
        """
        Initialize Redis cache for pattern caching.

        Args:
            session_id: Optional session identifier for cache isolation

        Returns:
            True if cache initialized successfully
        """
        if not self._cache_enabled:
            return False

        try:
            cache_manager = await get_cache_manager()
            if cache_manager and cache_manager.is_initialized():
                self.redis_cache = cache_manager.pattern_cache

                # Note: Cache warming removed - FilterPipelineExecutor handles caching in hybrid architecture

                logger.info("Redis pattern cache initialized successfully")
                return True
            else:
                logger.warning("Redis cache manager not available, falling back to in-memory cache")
                return False

        except Exception as e:
            logger.warning(f"Failed to initialize Redis cache: {e}")
            return False

    def getPatterns(self) -> None:
        """
        DEPRECATED: Pattern loading via MongoDB removed.

        Hybrid architecture uses FilterPipelineExecutor for pattern loading,
        which happens automatically during candidate selection.

        Raises:
            RuntimeError: Always raises - MongoDB mode no longer supported.
        """
        raise RuntimeError(
            "getPatterns() is not supported. Pattern loading runs through "
            "FilterPipelineExecutor during getCandidatesViaFilterPipeline()."
        )

    async def getPatternsAsync(self, session_id: Optional[str] = None, limit: int = 1000) -> None:
        """
        DEPRECATED: Pattern loading via MongoDB removed.

        Hybrid architecture uses FilterPipelineExecutor for pattern loading,
        which happens automatically during candidate selection.

        Args:
            session_id: Session identifier (unused)
            limit: Maximum number of patterns (unused)

        Raises:
            RuntimeError: Always raises - MongoDB mode no longer supported.
        """
        raise RuntimeError(
            "getPatternsAsync() is not supported. Pattern loading runs through "
            "FilterPipelineExecutor during getCandidatesViaFilterPipeline()."
        )

    def getCandidatesViaFilterPipeline(self, state: list[str]) -> set[str]:
        """
        Get candidate patterns using ClickHouse filter pipeline.

        Uses multi-stage filtering to reduce billions of patterns to thousands
        before loading into memory. Provides 100-300x performance improvement.

        Args:
            state: Current STM state (flattened token list)

        Returns:
            Set of pattern names that passed all filters

        Raises:
            RuntimeError: If hybrid architecture is not enabled
        """
        if not self.use_hybrid_architecture:
            raise RuntimeError("Hybrid architecture not enabled - cannot use filter pipeline")

        # Create filter executor if not already initialized
        if self.filter_executor is None:
            self.filter_executor = FilterPipelineExecutor(
                config=self.session_config,
                state=state,
                clickhouse_client=self.clickhouse_client,
                redis_client=self.redis_client,
                kb_id=self.kb_id,  # For ClickHouse partition pruning and node isolation
                bloom_filter=self.bloom_filter,
                extractor=self.extractor,
                # RESOLVED values -- the same ones the scorer uses below (see
                # self.recall_threshold / self.use_token_matching). The recall
                # bound is only safe because these are identical to the scorer's;
                # reading them from session_config instead would pick up None.
                recall_threshold=self.recall_threshold,
                use_token_matching=self.use_token_matching,
            )
        else:
            # Update state for new query
            self.filter_executor.state = state
            self.filter_executor.stage_metrics = []
            # Re-assign too: the executor is a long-lived cached object, and
            # these must never drift from what the scorer will use.
            self.filter_executor.recall_threshold = self.recall_threshold
            self.filter_executor.use_token_matching = self.use_token_matching

        # Execute pipeline
        logger.info(f"Executing filter pipeline on state with {len(state)} tokens")
        candidates = self.filter_executor.execute_pipeline()

        # Log metrics if enabled
        if self.session_config and getattr(self.session_config, 'enable_filter_metrics', True):
            metrics = self.filter_executor.get_metrics()
            logger.info(f"Filter pipeline complete: {metrics['final_candidates']} candidates "
                       f"after {metrics['total_stages']} stages")

        # Populate patterns_cache with filtered patterns (use flattened version for matching)
        # The executor has already cached pattern_data during database queries
        self.patterns_cache = {}
        for pattern_name in candidates:
            pattern_dict = self.filter_executor.patterns_cache.get(pattern_name, {})
            # Use pattern_data_flat for similarity matching (flattened list)
            pattern_data_flat = pattern_dict.get('pattern_data_flat')
            if pattern_data_flat:
                self.patterns_cache[pattern_name] = pattern_data_flat
                logger.debug(f"Loaded pattern {pattern_name[:20]}... with pattern_data_flat type={type(pattern_data_flat)}, "
                           f"len={len(pattern_data_flat) if pattern_data_flat else 0}, sample={pattern_data_flat[:3] if pattern_data_flat else None}")

        self.patterns_count = len(self.patterns_cache)
        logger.info(f"Loaded {self.patterns_count} filtered patterns into cache")

        return candidates

    def assignNewlyLearnedToWorkers(self, index: int, pattern_name: str,
                                   new_pattern: list[str]) -> None:
        """
        Record a newly learned pattern in the request cache.

        Args:
            index: Worker index (kept for backward compatibility, not used).
            pattern_name: Unique pattern identifier (e.g., 'PTRN|<hash>').
            new_pattern: Pattern data as flattened list of symbols.
        """
        self.patterns_count += 1
        self.patterns_cache[pattern_name] = new_pattern

        # Invalidate Redis cache when new patterns are learned
        if self.redis_cache:
            try:
                import asyncio
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # Schedule invalidation task
                    asyncio.create_task(self.redis_cache.invalidate_pattern_cache())
                else:
                    # Run directly if no event loop is running
                    asyncio.run(self.redis_cache.invalidate_pattern_cache())
            except Exception as e:
                logger.warning(f"Failed to invalidate pattern cache: {e}")

        logger.debug(f"Added new pattern {pattern_name} to the pattern cache")

    def delete_pattern(self, name: str) -> bool:
        """
        Delete pattern from the pattern cache.

        Args:
            name: Pattern name to delete

        Returns:
            True if pattern was found and deleted
        """
        if name not in self.patterns_cache:
            return False

        del self.patterns_cache[name]
        self.patterns_count -= 1

        # Clear from string cache if present (RapidFuzz optimization)
        if name in self._pattern_strings_cache:
            del self._pattern_strings_cache[name]

        logger.debug(f"Deleted pattern {name}")
        return True

    def release_request_data(self) -> None:
        """Drop the pattern data one prediction request loaded.

        A searcher cached for a session outlives its requests, and what a request
        loads is not cleared by the next one: the filter executor fills its
        patterns_cache with setdefault and never empties it. Without this, a
        cached searcher would keep every pattern row it has ever loaded -- the
        whole node under the default empty filter_pipeline -- once per cached
        session. After this the searcher holds what a newly built one holds.
        """
        self.patterns_cache = {}
        self.patterns_count = 0
        self._pattern_strings_cache = {}
        self.affinity_weights = None
        if self.filter_executor is not None:
            self.filter_executor.patterns_cache = {}

    def clearPatternsFromRAM(self) -> None:
        """
        Clear all patterns from memory.

        Removes all cached patterns. Used when
        clearing all memory or switching knowledge bases.
        """
        self.patterns_count = 0
        self._pattern_strings_cache.clear()  # Clear RapidFuzz string cache
        self.patterns_cache.clear()

    def _filter_retired_predictions(self, predictions: list[dict[str, Any]]):
        """Drop predictions for patterns this node has retired.

        Placed at the single point each path returns its ranked list, rather than
        at every stage that handles candidates. Retirement is rare and the Redis
        client here is synchronous (see connection_manager), so every extra
        barrier is a blocking round trip inside an async request for a feature
        most nodes never enable. One per exit path is enough: filtering is purely
        subtractive and the relative order of survivors is untouched, so a
        retired pattern cannot displace an active one by being dropped later.

        Returns the list unchanged when the node has no tombstones, which costs a
        single EXISTS against a key that does not exist.
        """
        if not predictions:
            return predictions
        if not self.redis_client:
            # Mirrors attach_pattern_metadata: degrade rather than raise. A
            # RedisWriter built with a None client raises in its constructor.
            logger.debug("No Redis client; skipping retired-pattern filter")
            return predictions

        names = [
            prediction.get('name')
            for prediction in predictions
            if isinstance(prediction, dict) and prediction.get('name')
        ]
        if not names:
            return predictions

        from kato.storage.redis_writer import RedisWriter
        retired = RedisWriter(self.kb_id, self.redis_client).get_retired_pattern_ids(names)
        if not retired:
            return predictions

        def is_active(prediction):
            name = prediction.get('name') or ''
            clean = name[5:] if name.startswith('PTRN|') else name
            return clean not in retired

        return [prediction for prediction in predictions if is_active(prediction)]

    async def causalBeliefAsync(self, state: list[str],
                               target_class_candidates: Optional[list[str]] = None,
                               stm_events: Optional[list[list[str]]] = None,
                               max_workers: Optional[int] = None,
                               batch_size: int = 100) -> list[dict[str, Any]]:
        """causalBelief, run on a thread so the event loop keeps serving."""
        return await run_in_thread(
            self.causalBelief, state, target_class_candidates, stm_events, max_workers, batch_size)

    def causalBelief(self, state: list[str],
                     target_class_candidates: Optional[list[str]] = None,
                     stm_events: Optional[list[list[str]]] = None,
                     max_workers: Optional[int] = None,
                     batch_size: int = 100) -> list[dict[str, Any]]:
        """
        Find the patterns that match ``state`` and build their predictions.

        Blocking: it queries ClickHouse and Redis and does seconds of CPU work
        on a large node. Callers on the event loop use causalBeliefAsync, or
        run it on a thread as PatternProcessor.predictPattern does.

        Candidates come from the ClickHouse filter pipeline. They are matched
        in batches on a thread pool (RapidFuzz releases the GIL), or on a
        process pool when PROCESS_POOL_CANDIDATE_THRESHOLD is set and exceeded.

        Args:
            state: Current state sequence (flattened STM).
            target_class_candidates: Must be empty. Restricting matching to
                named patterns is not supported: candidates are selected by
                the filter pipeline.
            stm_events: Event-structured STM, for event-aligned missing/extras.
            max_workers: Max pool workers (defaults to CPU count, capped at 8)
            batch_size: Number of patterns per batch for parallel processing

        Returns:
            List of prediction dictionaries sorted by potential/relevance.

        Raises:
            RuntimeError: If target_class_candidates is non-empty.
        """
        logger.info(f"*** causalBelief called with state={state}, target_class_candidates={target_class_candidates}")

        if target_class_candidates:
            # This used to go through the removed MongoDB branch, which raised
            # from getPatternsAsync() on an empty pattern cache and otherwise
            # matched only the named patterns. KATO never passes it; it is now
            # rejected outright rather than kept as a second candidate path.
            raise RuntimeError(
                "target_class_candidates is not supported: candidates are "
                "selected by the filter pipeline."
            )

        # No fallback - fail fast if filter pipeline fails
        candidates = list(self.getCandidatesViaFilterPipeline(state))
        logger.info(f"Filter pipeline returned {len(candidates)} candidates (async)")

        # Default max_workers to CPU count
        if max_workers is None:
            max_workers = min(multiprocessing.cpu_count(), 8)  # Cap at 8 to avoid overload

        active_list = self._match_and_build(state, candidates, max_workers, batch_size, stm_events)

        # Final threshold validation with defensive logging
        filtered_list = []
        below_threshold_count = 0
        for pred in active_list:
            similarity = pred.get('similarity', 0)
            if similarity >= (self.recall_threshold if self.recall_threshold is not None else 0.1):
                filtered_list.append(pred)
            else:
                # DEFENSIVE: Pattern below threshold detected - should have been filtered earlier
                below_threshold_count += 1
                logger.error(
                    f"THRESHOLD FILTER BUG (async): Pattern '{pred.get('name', 'unknown')}' "
                    f"with similarity {similarity:.4f} is below recall_threshold "
                    f"{self.recall_threshold:.4f}. This should have been filtered earlier!"
                )

        if below_threshold_count > 0:
            logger.error(
                f"THRESHOLD FILTER SUMMARY (async): {below_threshold_count}/{len(active_list)} predictions "
                f"were below recall_threshold={self.recall_threshold:.4f} and filtered out"
            )

        logger.debug(f"Final predictions after threshold filter: {len(filtered_list)}")

        filtered_list = self._filter_retired_predictions(filtered_list)

        # Sort by potential and return
        try:
            return sorted(filtered_list, key=itemgetter('potential'), reverse=True)
        except KeyError:
            # Fallback if potential is missing
            return sorted(filtered_list, key=lambda x: x.get('similarity', 0), reverse=True)

    def _match_and_build(self, state: list[str], candidates: list[str], max_workers: int,
                         batch_size: int,
                         stm_events: Optional[list[list[str]]]) -> list[dict[str, Any]]:
        """Match ``state`` against the candidates and build their predictions.

        Blocking, like causalBelief, which calls it.
        """
        # Split candidates into batches for parallel processing
        candidate_batches = [candidates[i:i + batch_size] for i in range(0, len(candidates), batch_size)]

        # Choose executor: ProcessPool for large candidate sets (bypasses GIL),
        # ThreadPool for smaller sets (lower overhead)
        use_process_pool = (
            PROCESS_POOL_CANDIDATE_THRESHOLD > 0
            and len(candidates) > PROCESS_POOL_CANDIDATE_THRESHOLD
        )
        fuzzy_token_threshold = self._fuzzy_token_threshold()

        if use_process_pool:
            # ProcessPoolExecutor: true CPU parallelism for GIL-bound extract_prediction_info
            # Use fewer workers than ThreadPool due to higher per-process overhead
            process_workers = min(multiprocessing.cpu_count(), 4)
            logger.debug(f"Using ProcessPoolExecutor with {process_workers} workers for {len(candidates)} candidates")

            with concurrent.futures.ProcessPoolExecutor(max_workers=process_workers) as executor:
                futures = []
                for batch in candidate_batches:
                    # Pattern data travels with the batch: it must be picklable.
                    items = self._batch_items(batch)
                    if items:
                        futures.append(executor.submit(
                            _process_batch_worker, state, items, self.recall_threshold,
                            self.use_token_matching, self.use_fast_matching,
                            fuzzy_token_threshold, self.affinity_weights))

                all_results = _collect_batch_results(futures)
        else:
            # ThreadPoolExecutor: lower overhead, effective when RapidFuzz releases GIL
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [
                    executor.submit(
                        _match_batch, state, self._batch_items(batch), self.recall_threshold,
                        self.use_token_matching, self.use_fast_matching,
                        fuzzy_token_threshold, self.affinity_weights, self.extractor)
                    for batch in candidate_batches
                ]

                all_results = _collect_batch_results(futures)

        logger.debug(f"Found {len(all_results)} matches above threshold (async parallel)")

        return self._build_predictions(all_results, max_workers, stm_events)

    def _batch_items(self, candidates: list[str]) -> list[tuple[str, list[str]]]:
        """(pattern_id, sequence) pairs for the candidates whose data is loaded."""
        return [(pid, self.patterns_cache[pid]) for pid in candidates if pid in self.patterns_cache]

    def _fuzzy_token_threshold(self) -> float:
        if not self.session_config:
            return 0.0
        return getattr(self.session_config, 'fuzzy_token_threshold', 0.0)

    def _build_predictions(self, results: list, max_workers: int, stm_events: Optional[list[list[str]]] = None) -> list[dict[str, Any]]:
        """
        Build Prediction objects from match results.

        Args:
            results: List of match results
            max_workers: Maximum concurrent workers
            stm_events: Original event-structured STM for calculating event-aligned missing/extras

        Returns:
            List of prediction dictionaries
        """
        if not results:
            return []

        # No metadata is loaded here. Predictions are built with placeholder
        # frequency/emotives and PatternProcessor.predictPattern fills them in:
        # the frequency of every candidate from Redis before it scores them,
        # and the emotives of the predictions it returns.
        #
        # Loading the metadata rows here meant one ClickHouse+Redis lookup per
        # matched pattern -- every pattern in the node when the default empty
        # filter_pipeline is in use -- to serve a list that is then cut to
        # max_predictions. At 6000 matches that was 12 chunked queries and
        # roughly a third of the request; the cost grew with the corpus while
        # the number of rows actually used never did. Nothing built here comes
        # from metadata: evidence, confidence, snr and fragmentation are all
        # computed in Prediction.__init__ from matcher output and the
        # patterns_data columns already cached by the filter pipeline. See
        # attach_pattern_metadata.

        # Built in batches, in order. A batch that raises is logged and left
        # out, as when the batches were gathered with return_exceptions=True.
        batch_size = max(1, len(results) // max_workers)
        active_list = []
        for i in range(0, len(results), batch_size):
            try:
                active_list.extend(
                    self._build_predictions_batch(results[i:i + batch_size], stm_events))
            except Exception as e:
                logger.error(f"Error building predictions batch: {e}")

        return active_list

    def _get_metadata_router(self):
        """Lazily build (and cache) a MetadataRouter scoped to this PatternSearcher.

        Returns None if either backing client is missing. The router is constructed
        once per PatternSearcher instance — instantiating ClickHouseWriter triggers
        a one-time-per-process DDL check, so caching here avoids that on every batch.
        """
        if self._metadata_router is not None:
            return self._metadata_router
        if not self.redis_client or not self.clickhouse_client:
            return None
        from kato.storage.clickhouse_writer import ClickHouseWriter
        from kato.storage.metadata_router import MetadataRouter
        from kato.storage.redis_writer import RedisWriter
        self._metadata_router = MetadataRouter(
            kb_id=self.kb_id,
            redis_writer=RedisWriter(self.kb_id, self.redis_client),
            clickhouse_writer=ClickHouseWriter(self.kb_id, self.clickhouse_client),
        )
        return self._metadata_router

    def attach_pattern_metadata(self, predictions: list[dict[str, Any]]) -> dict[str, Any]:
        """Fill in emotives on the given predictions, in place.

        Called by PatternProcessor.predictPattern after it has ranked the
        candidates and cut them to max_predictions, so the lookup covers only
        the predictions that are returned rather than every pattern that
        matched. Frequency is not set here: predictPattern reads it for every
        candidate before scoring, and the returned predictions keep the value
        their scores were computed from.

        Predictions with no metadata row keep the default set when they were
        built (no emotives).

        Returns the precomputed entropy/tf metrics from the same rows, so the
        caller does not have to read patterns_metadata a second time for them.
        Only patterns whose entropy is populated appear in it; callers treat
        absence as "compute at runtime".
        """
        if not predictions:
            return {}

        metadata_batch = self._load_metadata_batch([p['name'] for p in predictions])
        if not metadata_batch:
            return {}

        precomputed: dict[str, Any] = {}
        for prediction in predictions:
            metadata = metadata_batch.get(prediction['name'])
            if not metadata:
                continue

            prediction['emotives'] = metadata.get('emotives', {})

            if metadata.get('entropy') is not None:
                entry = {
                    'entropy': metadata['entropy'],
                    'normalized_entropy': metadata.get('normalized_entropy', 0.0),
                    'global_normalized_entropy': metadata.get('global_normalized_entropy', 0.0),
                }
                if metadata.get('tf_vector'):
                    entry['tf_vector'] = metadata['tf_vector']
                precomputed[prediction['name']] = entry

        return precomputed

    def _load_metadata_batch(self, pattern_hashes: list[str]) -> dict[str, Any]:
        """Load metadata for every pattern hash, in as few round-trips as possible.

        Metadata reads come from ClickHouse (frequency merged from Redis) via
        the MetadataRouter facade. Returns an empty dict when the router is
        unavailable or there is nothing to look up.

        Chunked because the names go into an ``IN`` list that is expanded into
        the statement text, and ClickHouse rejects anything over max_query_size
        (262144 bytes by default) with "Max query size exceeded". Each SHA1 name
        costs ~42 bytes quoted, so a whole-corpus lookup blows the limit at
        roughly 6000 patterns -- and the resulting failure is silent from the
        caller's point of view: metadata comes back empty and every prediction
        falls back to frequency=1 and default metrics. Same 500-per-chunk
        convention as FilterPipelineExecutor._execute_chunked_query.
        """
        if not pattern_hashes:
            return {}
        metadata_router = self._get_metadata_router()
        if not metadata_router:
            return {}

        metadata: dict[str, Any] = {}
        for start in range(0, len(pattern_hashes), METADATA_CHUNK_SIZE):
            chunk = pattern_hashes[start:start + METADATA_CHUNK_SIZE]
            metadata.update(metadata_router.get_metadata_batch(chunk))
        return metadata

    def _build_predictions_batch(
        self,
        batch: list,
        stm_events: Optional[list[list[str]]] = None,
    ) -> list[dict[str, Any]]:
        """
        Build predictions for a batch of results, without pattern metadata.

        frequency and emotives are left at their defaults; PatternProcessor
        fills them in. See attach_pattern_metadata.

        Args:
            batch: Batch of match results
            stm_events: Original event-structured STM for calculating event-aligned missing/extras

        Returns:
            List of prediction dictionaries for this batch
        """
        predictions = []

        if not batch:
            return predictions

        if self.filter_executor is None:
            raise RuntimeError("FilterPipelineExecutor not initialized - hybrid architecture required")

        for result in batch:
            if len(result) >= 9:
                pattern_hash, pattern, matching_intersection, past, present, missing, extras, similarity, number_of_blocks, anomalies = result[:10]
                # Extract weighted_similarity if present (11th element = index 10)
                weighted_similarity = result[10] if len(result) > 10 else None
                alignment = result[11] if len(result) > 11 else None

                # Hybrid architecture: pattern data already in filter_executor cache from pipeline
                pattern_dict = self.filter_executor.patterns_cache.get(pattern_hash, {})
                if pattern_dict:
                    # frequency and emotives are placeholders here. Nothing
                    # computed while a prediction is built reads them:
                    # predictPattern reads every candidate's frequency before
                    # it scores them, and attach_pattern_metadata fills in the
                    # emotives of the predictions that are returned. These
                    # defaults are the ones a pattern with no metadata row
                    # keeps, so a pattern that genuinely has none is unaffected.
                    pattern_data = {
                        'name': pattern_hash,
                        'pattern_data': pattern_dict.get('pattern_data', []),
                        'length': pattern_dict.get('length', 0),
                        'frequency': 1,
                        'emotives': {},
                    }

                    pred = Prediction(
                        pattern_data,
                        matching_intersection,
                        past, present,
                        missing,
                        extras,
                        similarity,
                        number_of_blocks,
                        fuzzy_matches=anomalies,
                        stm_events=stm_events,
                        weighted_similarity=weighted_similarity,
                        alignment=alignment,
                    )
                    predictions.append(pred)

        return predictions

    def close(self):
        """
        DEPRECATED: Do not close shared database connections.

        PatternSearcher uses a MongoDB connection managed by OptimizedConnectionManager.
        Closing the connection from one searcher would break all other processors.
        Connection lifecycle is managed centrally by the connection manager.
        """
        # DO NOT CLOSE SHARED CONNECTION - it's managed by OptimizedConnectionManager
        # self.connection.close()  # REMOVED: This breaks other processors using same connection
        logger.debug(f"PatternSearcher.close() called for {self.kb_id} - connection managed centrally, no action taken")
        return


