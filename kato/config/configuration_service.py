"""
Configuration Service for KATO

This service provides centralized configuration management, handling:
- Default configuration extraction from settings
- Session-level configuration overrides
- Validation and consistency across components
- Configuration merging and resolution

This eliminates duplication of default settings extraction across
ProcessorManager, FastAPI service, and other components.
"""

import logging
from dataclasses import dataclass
from typing import Any, Optional

from kato.config.session_config import (
    DEFAULT_RETURN_VECTOR_SEARCH_RESULTS,
    DEFAULT_VECTOR_EVENT_MODE,
    DEFAULT_VECTOR_SEARCH_LIMIT,
    SessionConfiguration,
    config_value_errors,
)
from kato.config.settings import Settings

logger = logging.getLogger('kato.config.configuration_service')


@dataclass
class ResolvedConfiguration:
    """
    Resolved configuration combining defaults with session overrides.

    This represents the final configuration that should be applied
    to a processor or operation.
    """
    # Learning Configuration
    max_pattern_length: int
    persistence: int
    recall_threshold: float
    stm_mode: str

    # Processing Configuration
    indexer_type: str
    vector_event_mode: str
    vector_search_limit: int
    return_vector_search_results: bool
    max_predictions: int
    sort_symbols: bool
    process_predictions: bool
    use_token_matching: bool
    rank_sort_algo: str

    # Source tracking
    source_session_id: Optional[str] = None
    source_node_id: Optional[str] = None
    overrides_applied: dict[str, Any] = None


class ConfigurationService:
    """
    Centralized configuration management for KATO.

    This service provides a single source of truth for:
    - Default configuration values from settings
    - Session-specific configuration overrides
    - Configuration validation and consistency
    - Configuration merging and resolution
    """

    def __init__(self, settings: Settings):
        """
        Initialize the configuration service.

        Args:
            settings: KATO settings instance
        """
        self.settings = settings
        logger.info("ConfigurationService initialized")

    def get_default_configuration(self) -> dict[str, Any]:
        """
        Extract default configuration from settings.

        This is the single source of truth for default values,
        eliminating duplication across components.

        Returns:
            Dictionary with default configuration values
        """
        return {
            # Learning Configuration
            'max_pattern_length': self.settings.learning.max_pattern_length,
            'persistence': self.settings.learning.persistence,
            'recall_threshold': self.settings.learning.recall_threshold,
            'stm_mode': self.settings.learning.stm_mode,

            # Processing Configuration
            'indexer_type': self.settings.processing.indexer_type,
            'vector_event_mode': DEFAULT_VECTOR_EVENT_MODE,
            'vector_search_limit': DEFAULT_VECTOR_SEARCH_LIMIT,
            'return_vector_search_results': DEFAULT_RETURN_VECTOR_SEARCH_RESULTS,
            'max_predictions': self.settings.processing.max_predictions,
            'sort_symbols': self.settings.processing.sort_symbols,
            'sort': self.settings.processing.sort_symbols,  # Alias for backward compatibility
            'process_predictions': self.settings.processing.process_predictions,
            'use_token_matching': self.settings.processing.use_token_matching,
            'fuzzy_token_threshold': self.settings.processing.fuzzy_token_threshold,
            'rank_sort_algo': self.settings.processing.rank_sort_algo,

            # Filter Pipeline Configuration (defaults based on documentation)
            'filter_pipeline': [],
            'jaccard_threshold': 0.3,
            'jaccard_min_overlap': 2,
            'minhash_threshold': 0.7,
            'minhash_bands': 20,
            'minhash_rows': 5,
            'minhash_num_hashes': 100,
            'bloom_false_positive_rate': 0.01,
            'max_candidates_per_stage': 100000,
            'enable_filter_metrics': True
        }

    def resolve_configuration(
        self,
        session_config: Optional[SessionConfiguration] = None,
        session_id: Optional[str] = None,
        node_id: Optional[str] = None
    ) -> ResolvedConfiguration:
        """
        Resolve final configuration by merging defaults with session overrides.

        Args:
            session_config: Optional session-specific configuration
            session_id: Session ID for tracking
            node_id: Node ID for tracking

        Returns:
            ResolvedConfiguration with final values and source tracking
        """
        # Start with defaults
        defaults = self.get_default_configuration()

        # Track which values were overridden
        overrides_applied = {}

        # Apply session overrides if provided
        if session_config:
            merged = session_config.merge_with_defaults(defaults)

            # Track which values were overridden
            for key, value in merged.items():
                if key in defaults and defaults[key] != value:
                    overrides_applied[key] = {
                        'default': defaults[key],
                        'override': value,
                        'source': 'session_config'
                    }
        else:
            merged = defaults

        # Create resolved configuration
        resolved = ResolvedConfiguration(
            max_pattern_length=merged['max_pattern_length'],
            persistence=merged['persistence'],
            recall_threshold=merged['recall_threshold'],
            stm_mode=merged['stm_mode'],
            indexer_type=merged['indexer_type'],
            vector_event_mode=merged['vector_event_mode'],
            vector_search_limit=merged['vector_search_limit'],
            return_vector_search_results=merged['return_vector_search_results'],
            max_predictions=merged['max_predictions'],
            sort_symbols=merged['sort'],
            process_predictions=merged['process_predictions'],
            use_token_matching=merged['use_token_matching'],
            rank_sort_algo=merged['rank_sort_algo'],
            source_session_id=session_id,
            source_node_id=node_id,
            overrides_applied=overrides_applied
        )

        if overrides_applied:
            logger.debug(
                f"Configuration resolved for session {session_id}, node {node_id} "
                f"with {len(overrides_applied)} overrides: {list(overrides_applied.keys())}"
            )

        return resolved

    def normalize_session_config(
        self,
        updates: dict[str, Any],
        current: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Derive `sort_symbols` from `use_token_matching`, and warn on a mismatch.

        The two settings are not independent. Token-level matching compares
        sorted symbols; character-level matching compares the event as written,
        so sorting it corrupts the comparison. Callers overwhelmingly think in
        terms of which matching mode they want, so supplying `use_token_matching`
        alone derives the sorting to match it.

        This used to live inline in the config-update endpoint only, so
        `POST /sessions/{id}/config` with `use_token_matching: false` set
        `sort_symbols` false, while `POST /sessions` with the same body left it
        true -- character-level matching over sorted symbols, which is nobody's
        intent. Both paths now call this, so the two agree.

        The pairing is one-directional on purpose. `use_token_matching` selects
        the algorithm and `sort_symbols` follows from it; deriving the algorithm
        from a sorting flag would be a surprising thing for that flag to do.

        A caller that sets both to conflicting values keeps what it asked for and
        gets a warning -- the combination is occasionally deliberate in tests, and
        rejecting it would break them. The warning is raised against the
        *effective* pair, not just the supplied one, so setting `sort_symbols`
        alone against an opposing stored value is caught too.

        Args:
            updates: the fields supplied in this call.
            current: configuration already in force, for an update. Omit on
                create, where system defaults are the baseline.

        Returns:
            A new dict; `updates` is not mutated.
        """
        normalized = dict(updates)

        if 'use_token_matching' in normalized and 'sort_symbols' not in normalized:
            normalized['sort_symbols'] = normalized['use_token_matching']
            logger.info(
                "Derived sort_symbols=%s from use_token_matching=%s",
                normalized['sort_symbols'], normalized['use_token_matching'],
            )

        baseline = current if current is not None else self.get_default_configuration()
        token_matching = normalized.get(
            'use_token_matching', baseline.get('use_token_matching')
        )
        sort_symbols = normalized.get('sort_symbols', baseline.get('sort_symbols'))

        if (token_matching is not None and sort_symbols is not None
                and bool(token_matching) != bool(sort_symbols)):
            logger.warning(
                "Configuration mismatch: use_token_matching=%s with sort_symbols=%s. "
                "Token-level matching compares sorted symbols and character-level "
                "matching compares them as written, so this pairing will match "
                "differently than either mode alone. Keeping the requested values.",
                token_matching, sort_symbols,
            )

        return normalized

    def validate_configuration_update(self, updates: dict[str, Any]) -> dict[str, str]:
        """
        Validate configuration updates before applying them.

        The rules are session_config.config_value_errors, the same ones
        SessionConfiguration.validate() applies, so the two cannot disagree.

        Args:
            updates: Dictionary of configuration updates (an unknown stm_mode
                is normalised to 'CLEAR' in place)

        Returns:
            Dictionary of validation errors, field -> message (empty if all valid)
        """
        return config_value_errors(updates)


# Global configuration service instance (singleton pattern)
_configuration_service: Optional[ConfigurationService] = None


def get_configuration_service(settings: Optional[Settings] = None) -> ConfigurationService:
    """
    Get or create the global configuration service instance.

    Args:
        settings: Optional settings instance (required for first call)

    Returns:
        ConfigurationService instance
    """
    global _configuration_service
    if _configuration_service is None:
        if settings is None:
            from kato.config.settings import get_settings
            settings = get_settings()
        _configuration_service = ConfigurationService(settings)
    return _configuration_service


def reset_configuration_service():
    """Reset the global configuration service (for testing)."""
    global _configuration_service
    _configuration_service = None
