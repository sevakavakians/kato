"""
Session-specific configuration management for KATO.

This module provides per-session configuration capabilities, allowing each session
to have its own set of runtime-modifiable parameters. This replaces the previous
approach of having multiple Docker containers with different configurations.
"""

import difflib
import logging
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger('kato.config.session_config')

# Filter names accepted in `filter_pipeline`. Shared with
# ConfigurationService.validate_configuration_update so the two validators
# cannot drift -- a name valid in one and not the other produces a rejection
# with no useful message, which is what happened when 'length' was removed.
VALID_FILTERS = ['minhash', 'jaccard', 'bloom', 'rapidfuzz']

# Values accepted for `rank_sort_algo`: every numeric metric of a prediction.
# Predictions are ranked highest value first, whichever metric is chosen.
# Shared with ConfigurationService.validate_configuration_update, for the same
# reason as VALID_FILTERS.
VALID_RANK_SORT_ALGORITHMS = [
    'potential', 'good_odds',
    'similarity', 'evidence', 'confidence', 'snr', 'fragmentation', 'frequency',
    'bayesian_posterior', 'bayesian_prior', 'bayesian_likelihood',
    'predictive_information', 'confluence',
    'entropy', 'normalized_entropy', 'global_normalized_entropy',
    'tfidf_score', 'itfdf_similarity',
    'event_cohesion', 'onset_alignment',
    'weighted_similarity', 'weighted_evidence', 'weighted_confidence', 'weighted_snr',
]

DEFAULT_VECTOR_EVENT_MODE = 'neighbors_plus_self'
VECTOR_EVENT_MODE_SELF_ONLY = 'self_only'
# Nearest-neighbour count for a vector observation. This is 3, not a larger
# value, because the retrieved IDs become symbols in the STM event and so
# feed the learned pattern's SHA1. Raising the default would change the
# identity of patterns learned from vector input, making an existing corpus
# non-comparable with anything learned afterwards. Raise it per session via
# vector_search_limit instead.
DEFAULT_VECTOR_SEARCH_LIMIT = 3
MAX_VECTOR_SEARCH_LIMIT = 100
# The most dimensions a vector may have: Qdrant refuses a collection of larger
# vectors. An observed vector has 1 to MAX_VECTOR_DIMENSION numbers.
MAX_VECTOR_DIMENSION = 65536
DEFAULT_RETURN_VECTOR_SEARCH_RESULTS = False
VALID_VECTOR_EVENT_MODES = frozenset({
    DEFAULT_VECTOR_EVENT_MODE,
    VECTOR_EVENT_MODE_SELF_ONLY,
})


# The configuration fields a client may set on a session (config update and
# create), in the order the config responses list them. Identity and
# bookkeeping fields (session_id, node_id, created_at, updated_at, version) are
# not among them. Every other SessionConfiguration field must be listed here
# (tests/tests/unit/test_config_keys.py checks it).
CONFIG_KEYS = (
    'max_pattern_length', 'persistence', 'recall_threshold',
    'return_vector_search_results', 'max_predictions',
    'process_predictions',
    'use_token_matching', 'fuzzy_token_threshold', 'stm_mode', 'rank_sort_algo', 'potential_weights',
    'affinity_emotive',
    # Filter pipeline fields
    'filter_pipeline',
    'jaccard_threshold', 'jaccard_min_overlap',
    'minhash_threshold', 'minhash_bands', 'minhash_rows', 'minhash_num_hashes',
    'bloom_false_positive_rate', 'max_candidates_per_stage',
)
CONFIG_FIELDS = frozenset(CONFIG_KEYS)

# The terms `potential` adds, in order: a session's `potential_weights` gives
# one weight for each, in this order (kato/informatics/prediction_metrics.py,
# POTENTIAL_WEIGHTS, holds the fitted defaults and the terms' definitions).
POTENTIAL_TERMS = (
    'snr', 'fragmentation', 'inverse_fragmentation', 'last_event_matched',
    'last_event_share', 'recency_07', 'recency_09', 'tversky',
    'cosine_idf_present', 'evidence_to_end', 'log_frequency',
)

# Keys a session configuration refuses, with where each is set. A node value
# shapes what the node stores (event order and vector symbols are part of a
# pattern's name), so every session of the node has to agree on it; a session
# cannot set it for the others. Session create and config update answer 400
# naming the key.
NODE_CONFIG_PATH = "POST /sessions/{session_id}/node-config"
REFUSED_SESSION_KEYS = {
    'sort_symbols': f'Set per node, not per session: {NODE_CONFIG_PATH}',
    'sort': f'Set per node as sort_symbols, not per session: {NODE_CONFIG_PATH}',
    'vector_event_mode': f'Set per node, not per session: {NODE_CONFIG_PATH}',
    'vector_search_limit': f'Set per node, not per session: {NODE_CONFIG_PATH}',
    'indexer_type': ('Not a setting: a node stores its vectors in its Qdrant collection '
                     'and matches them by nearest-neighbour search'),
    'enable_filter_metrics': 'Set on the server: ENABLE_FILTER_METRICS',
}

# Identity and bookkeeping fields of a SessionConfiguration.
IDENTITY_FIELDS = ('session_id', 'node_id', 'created_at', 'updated_at', 'version')


VALID_STM_MODES = ['CLEAR', 'ROLLING']

# Session defaults: the value a session uses for a field it has not set.
DEFAULT_MAX_PATTERN_LENGTH = 0          # manual learning only
DEFAULT_RECALL_THRESHOLD = 0.1
DEFAULT_STM_MODE = 'CLEAR'
DEFAULT_MAX_PREDICTIONS = 100
DEFAULT_PROCESS_PREDICTIONS = True
DEFAULT_USE_TOKEN_MATCHING = True
DEFAULT_FUZZY_TOKEN_THRESHOLD = 0.0     # fuzzy token matching off
DEFAULT_RANK_SORT_ALGO = 'potential'

# Node defaults: the value a node uses until it sets its own (POST
# /sessions/{session_id}/node-config).
NODE_DEFAULT_SORT_SYMBOLS = True

# A node's maximum emotives window until it sets its own (POST
# /sessions/{session_id}/node-config). A session without its own `persistence`
# reads this many of the newest entries.
NODE_DEFAULT_PERSISTENCE = 5

# Every node configuration field with its default (POST
# /sessions/{session_id}/node-config sets the node's own).
NODE_DEFAULTS = {
    'max_persistence': NODE_DEFAULT_PERSISTENCE,
    'sort_symbols': NODE_DEFAULT_SORT_SYMBOLS,
    'vector_event_mode': DEFAULT_VECTOR_EVENT_MODE,
    'vector_search_limit': DEFAULT_VECTOR_SEARCH_LIMIT,
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float))


def _in_range(value: Any, low: float, high: float, *, low_open: bool = False) -> bool:
    if not _is_number(value):
        return False
    return (low < value if low_open else low <= value) and value <= high


def config_value_errors(values: dict[str, Any]) -> dict[str, str]:
    """The one rule set for session configuration values: field -> message.

    Checks only the keys present (None means "use the default" and is always
    allowed). Session create, config update and SessionConfiguration.validate()
    all use it, so a value is accepted or refused the same way on every path
    and every refusal names its field. An unknown stm_mode is normalised to
    'CLEAR' in `values` (as before) rather than refused.
    """
    errors: dict[str, str] = {}

    # A key that names no session setting is refused, not dropped: a typo such
    # as recal_threshold would otherwise leave the session on the default
    # with no sign of it. The keys REFUSED_SESSION_KEYS names get their own
    # message below.
    for key in values:
        if key not in CONFIG_FIELDS and key not in REFUSED_SESSION_KEYS:
            close = difflib.get_close_matches(str(key), CONFIG_KEYS, n=1)
            errors[key] = 'Not a session setting' + (f'; did you mean {close[0]}?' if close else '')

    def check(key, ok, message):
        if key in values and values[key] is not None and not ok(values[key]):
            errors[key] = message

    check('recall_threshold', lambda v: not isinstance(v, bool) and _in_range(v, 0.0, 1.0, low_open=True),
          'Must be a number greater than 0.0 and at most 1.0. A threshold of 0 accepts every '
          'pattern regardless of similarity and is never a useful setting.')
    check('persistence', lambda v: isinstance(v, int) and 1 <= v <= 100, 'Must be an integer between 1 and 100')
    check('max_pattern_length', lambda v: isinstance(v, int) and v >= 0, 'Must be a non-negative integer')
    check('max_predictions', lambda v: isinstance(v, int) and 1 <= v <= 10000, 'Must be an integer between 1 and 10000')
    check('fuzzy_token_threshold', lambda v: _in_range(v, 0.0, 1.0), 'Must be a number between 0.0 and 1.0')
    for key, message in REFUSED_SESSION_KEYS.items():
        if key in values:
            errors[key] = message
    for key in ('process_predictions', 'use_token_matching', 'return_vector_search_results'):
        check(key, lambda v: isinstance(v, bool), 'Must be a boolean (true/false)')
    check('rank_sort_algo', lambda v: isinstance(v, str) and v in VALID_RANK_SORT_ALGORITHMS,
          f'Must be one of: {", ".join(VALID_RANK_SORT_ALGORITHMS)}')

    weights = values.get('potential_weights')
    if weights is not None and not (
            isinstance(weights, list) and len(weights) == len(POTENTIAL_TERMS)
            and all(_is_number(w) and not isinstance(w, bool) and math.isfinite(w) for w in weights)):
        errors['potential_weights'] = (
            f'Must be a list of {len(POTENTIAL_TERMS)} finite numbers: the weights of '
            f'{", ".join(POTENTIAL_TERMS)}, in that order')

    pipeline = values.get('filter_pipeline')
    if pipeline is not None:
        if not isinstance(pipeline, list) or not all(isinstance(v, str) for v in pipeline):
            errors['filter_pipeline'] = 'Must be a list of filter names'
        else:
            unknown = [v for v in pipeline if v not in VALID_FILTERS]
            if unknown:
                # State the requirement only; version history belongs in the changelog.
                errors['filter_pipeline'] = (f'Unknown filter(s): {", ".join(repr(u) for u in unknown)}. '
                                             f'Valid filters: {", ".join(VALID_FILTERS)}.')

    check('jaccard_threshold', lambda v: _in_range(v, 0.0, 1.0), 'Must be a number between 0.0 and 1.0')
    check('jaccard_min_overlap', lambda v: _is_number(v) and v >= 1, 'Must be at least 1')
    check('minhash_threshold', lambda v: _in_range(v, 0.0, 1.0), 'Must be a number between 0.0 and 1.0')
    check('minhash_bands', lambda v: _in_range(v, 1, 100), 'Must be between 1 and 100')
    check('minhash_rows', lambda v: _in_range(v, 1, 20), 'Must be between 1 and 20')
    check('minhash_num_hashes', lambda v: _in_range(v, 10, 256), 'Must be between 10 and 256')
    check('bloom_false_positive_rate', lambda v: _in_range(v, 0.0001, 0.1), 'Must be between 0.0001 and 0.1')
    check('max_candidates_per_stage', lambda v: _is_number(v) and v >= 100, 'Must be at least 100')

    mode = values.get('stm_mode')
    if mode is not None:
        if not isinstance(mode, str):
            errors['stm_mode'] = 'Must be a string'
        elif mode not in VALID_STM_MODES:
            logger.warning(f"Invalid stm_mode '{mode}', normalizing to 'CLEAR'")
            values['stm_mode'] = 'CLEAR'
    return errors


@dataclass
class SessionConfiguration:
    """
    Session-specific configuration that can be dynamically modified.

    All parameters default to None, which means "use system default".
    When a value is set, it overrides the system default for that session.

    This enables users to create sessions with different processing
    characteristics.
    """

    # Learning Configuration
    max_pattern_length: int | None = None  # 0+ (0 = manual learning only)
    persistence: int | None = None  # 1-100 (emotive window size)
    recall_threshold: float | None = None  # 0.0-1.0 (pattern matching threshold)
    stm_mode: str | None = None  # STM mode after auto-learning ('CLEAR' or 'ROLLING')

    # Processing Configuration
    return_vector_search_results: bool | None = None  # Include request-local search diagnostics
    max_predictions: int | None = None  # 1-10000 (prediction limit)
    process_predictions: bool | None = None  # Whether to process predictions
    use_token_matching: bool | None = None  # Token-level vs character-level matching
    fuzzy_token_threshold: float | None = None  # 0.0-1.0 (fuzzy token matching threshold, 0=disabled)
    rank_sort_algo: str | None = None  # Ranking algorithm for predictions (e.g., 'potential', 'similarity')
    # The weights `potential` gives its terms, one per POTENTIAL_TERMS entry in
    # that order (None = the fitted defaults, prediction_metrics.POTENTIAL_WEIGHTS)
    potential_weights: list[float] | None = None
    affinity_emotive: str | None = None  # Emotive name for affinity-weighted matching (None = disabled)

    # Filter Pipeline Configuration
    filter_pipeline: list[str] | None = None  # Ordered list of filter names

    # Jaccard Filter Parameters
    jaccard_threshold: float | None = None  # Minimum Jaccard similarity (default: 0.3)
    jaccard_min_overlap: int | None = None  # Minimum absolute token overlap count (default: 2)

    # MinHash/LSH Filter Parameters
    minhash_threshold: float | None = None  # Estimated Jaccard threshold for LSH (default: 0.7)
    minhash_bands: int | None = None  # Number of LSH bands (default: 20)
    minhash_rows: int | None = None  # Rows per LSH band (default: 5)
    minhash_num_hashes: int | None = None  # Total MinHash signature size (default: 100)

    # Bloom Filter Parameters
    bloom_false_positive_rate: float | None = None  # Bloom filter FPR (default: 0.01)

    # Pipeline Control Parameters
    max_candidates_per_stage: int | None = None  # Safety limit per stage (default: 100000)

    # Metadata
    session_id: str = field(default="")
    node_id: str = field(default="")
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    version: int = field(default=1)

    def validation_errors(self) -> dict[str, str]:
        """Field -> message for every invalid value (config_value_errors on this
        configuration). An unknown stm_mode is normalised to 'CLEAR'."""
        values = {key: getattr(self, key) for key in CONFIG_FIELDS}
        errors = config_value_errors(values)
        if values.get('stm_mode') != self.stm_mode:
            self.stm_mode = values['stm_mode']
        return errors

    def validate(self) -> bool:
        """
        Validate all configuration parameters are within acceptable ranges.

        Returns:
            True if all parameters are valid, False otherwise
        """
        errors = self.validation_errors()
        for key, message in errors.items():
            logger.error(f"Invalid {key}: {getattr(self, key)!r} ({message})")
        return not errors

    def update(self, updates: dict[str, Any]) -> bool:
        """
        Update configuration with new values.

        Only configuration fields (CONFIG_FIELDS) are applied; any other key
        is skipped. The API refuses such a key before it gets here
        (config_value_errors), and the skip stays as a second line: applying
        any attribute name let a request overwrite methods (to_dict) or the
        instance dict (__dict__), which broke the session.

        Args:
            updates: Dictionary of parameter updates

        Returns:
            True if update was successful, False if validation failed
        """
        # Store original values in case we need to rollback
        original_values = {}

        try:
            for key, value in updates.items():
                if key in CONFIG_FIELDS:
                    original_values[key] = getattr(self, key)
                    setattr(self, key, value)

            # Validate after updates
            if not self.validate():
                # Rollback changes
                for key, value in original_values.items():
                    setattr(self, key, value)
                return False

            # Update metadata
            self.updated_at = datetime.now(timezone.utc)
            self.version += 1

            return True

        except Exception as e:
            logger.error(f"Update failed: {e}")
            # Rollback changes
            for key, value in original_values.items():
                setattr(self, key, value)
            return False

    def merge_with_defaults(self, defaults: dict[str, Any]) -> dict[str, Any]:
        """
        Merge session configuration with system defaults.

        Session values override defaults where set (not None).

        Args:
            defaults: System default configuration

        Returns:
            Merged configuration dictionary
        """
        merged = defaults.copy()

        # Override with session values where set
        for key, value in asdict(self).items():
            if key in CONFIG_FIELDS and value is not None:
                merged[key] = value

        return merged

    def to_dict(self) -> dict[str, Any]:
        """
        Convert configuration to dictionary for serialization.

        Returns:
            Dictionary representation of configuration
        """
        data = asdict(self)
        # Convert datetime to ISO format for serialization
        data['created_at'] = self.created_at.isoformat()
        data['updated_at'] = self.updated_at.isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'SessionConfiguration':
        """
        Create SessionConfiguration from dictionary.

        Args:
            data: Dictionary with configuration values

        Returns:
            SessionConfiguration instance
        """
        # Filter only valid fields
        valid_fields = CONFIG_FIELDS | {'session_id', 'node_id', 'version'}

        filtered_data = {k: v for k, v in data.items() if k in valid_fields}

        # Handle datetime fields
        if 'created_at' in data:
            if isinstance(data['created_at'], str):
                filtered_data['created_at'] = datetime.fromisoformat(data['created_at'])
            else:
                filtered_data['created_at'] = data['created_at']

        if 'updated_at' in data:
            if isinstance(data['updated_at'], str):
                filtered_data['updated_at'] = datetime.fromisoformat(data['updated_at'])
            else:
                filtered_data['updated_at'] = data['updated_at']

        # Sessions persisted before recall_threshold=0 was rejected can still be
        # sitting in Redis. Rehydration must not fail on them -- that would break
        # live sessions across an upgrade -- so drop the value and fall back to
        # the system default, loudly.
        if filtered_data.get('recall_threshold') is not None \
                and not 0.0 < filtered_data['recall_threshold'] <= 1.0:
            logger.warning(
                "Session %s has recall_threshold=%s, outside the permitted range "
                "(> 0.0 and <= 1.0); falling back to the system default.",
                filtered_data.get('session_id', '<unknown>'),
                filtered_data['recall_threshold'],
            )
            filtered_data['recall_threshold'] = None

        return cls(**filtered_data)

    def get_config_only(self) -> dict[str, Any]:
        """
        Get only the configuration parameters (exclude metadata and topology).

        Returns:
            Dictionary of configuration parameters only (only non-None values)
        """
        config = {}
        for key in CONFIG_KEYS:
            value = getattr(self, key)
            if value is not None:
                config[key] = value

        return config

    def get_effective_config(self, defaults: dict[str, Any]) -> dict[str, Any]:
        """
        Get effective configuration with all configurable items.

        Merges session configuration with system defaults, returning ALL
        configurable items with their effective values (session override or default).

        Args:
            defaults: System default configuration dictionary

        Returns:
            Dictionary of all configuration parameters with effective values
        """
        config = {}
        # For each config key, use session value if set, otherwise use default
        for key in CONFIG_KEYS:
            session_value = getattr(self, key)
            if session_value is not None:
                # Session has override for this key
                config[key] = session_value
            elif key in defaults:
                # Use default value
                config[key] = defaults[key]
            # else: neither session nor default has this key (skip it)

        return config

