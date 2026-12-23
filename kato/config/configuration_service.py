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
from typing import Any

from kato.config.session_config import (
    DEFAULT_FUZZY_TOKEN_THRESHOLD,
    DEFAULT_MAX_PATTERN_LENGTH,
    DEFAULT_MAX_PREDICTIONS,
    DEFAULT_PROCESS_PREDICTIONS,
    DEFAULT_RANK_SORT_ALGO,
    DEFAULT_RECALL_THRESHOLD,
    DEFAULT_RETURN_VECTOR_SEARCH_RESULTS,
    DEFAULT_STM_MODE,
    DEFAULT_USE_TOKEN_MATCHING,
    SessionConfiguration,
    config_value_errors,
)
from kato.config.settings import Settings
from kato.informatics.prediction_metrics import POTENTIAL_WEIGHTS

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
    persistence: int | None
    recall_threshold: float
    stm_mode: str

    # Processing Configuration
    return_vector_search_results: bool
    max_predictions: int
    process_predictions: bool
    use_token_matching: bool
    rank_sort_algo: str

    # Source tracking
    source_session_id: str | None = None
    source_node_id: str | None = None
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
        The session defaults: the value a session uses for a field it has not set.

        This is the single source of truth for default values,
        eliminating duplication across components.

        Returns:
            Dictionary with default configuration values
        """
        return {
            # Learning Configuration
            'max_pattern_length': DEFAULT_MAX_PATTERN_LENGTH,
            'recall_threshold': DEFAULT_RECALL_THRESHOLD,
            'stm_mode': DEFAULT_STM_MODE,

            # Processing Configuration
            'return_vector_search_results': DEFAULT_RETURN_VECTOR_SEARCH_RESULTS,
            'max_predictions': DEFAULT_MAX_PREDICTIONS,
            'process_predictions': DEFAULT_PROCESS_PREDICTIONS,
            'use_token_matching': DEFAULT_USE_TOKEN_MATCHING,
            'fuzzy_token_threshold': DEFAULT_FUZZY_TOKEN_THRESHOLD,
            'rank_sort_algo': DEFAULT_RANK_SORT_ALGO,
            'potential_weights': list(POTENTIAL_WEIGHTS.values()),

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
        }

    def resolve_configuration(
        self,
        session_config: SessionConfiguration | None = None,
        session_id: str | None = None,
        node_id: str | None = None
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
            persistence=merged.get('persistence'),
            recall_threshold=merged['recall_threshold'],
            stm_mode=merged['stm_mode'],
            return_vector_search_results=merged['return_vector_search_results'],
            max_predictions=merged['max_predictions'],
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
_configuration_service: ConfigurationService | None = None


def get_configuration_service(settings: Settings | None = None) -> ConfigurationService:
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
