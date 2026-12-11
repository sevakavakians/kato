"""
Memory Manager for KATO - STATELESS VERSION

Provides stateless helper functions for memory operations.
All functions take state as input and return new state as output.
No mutation of state - follows functional programming principles.

ARCHITECTURE: After v3.0 stateless refactor
- No instance variables for session state
- All methods are static or class methods
- State is passed as parameters
- State is returned as new objects (no mutation)
"""

import logging
from typing import Any

from kato.exceptions import KatoV2Exception, MemoryOperationError
from kato.informatics.metrics import average_emotives

logger = logging.getLogger('kato.workers.memory_manager')


class MemoryManager:
    """
    Stateless memory operation helpers for KATO processor.

    This class provides pure functions for:
    - STM state transformations
    - Emotives processing and accumulation
    - Metadata processing and accumulation
    - Percept data construction

    All methods are stateless - they take state as input and return new state.
    No instance variables hold session-specific state.
    """

    def __init__(self, pattern_processor, vector_processor):
        """
        Initialize memory manager with references to LTM processors.

        Args:
            pattern_processor: Reference to pattern processor (for LTM operations only)
            vector_processor: Reference to vector processor (for LTM operations only)

        Note: These references are for LTM operations (shared by design).
              Session-specific state is NOT stored here.
        """
        self.pattern_processor = pattern_processor
        self.vector_processor = vector_processor
        logger.debug("MemoryManager initialized (stateless)")

    # =========================================================================
    # STATE CREATION AND RESET
    # =========================================================================

    def clear_all_memory(self, pattern_processor, vector_processor) -> None:
        """
        Clear all memory (both STM and LTM) - SIDE EFFECT operation.

        This is a destructive operation that clears:
        - Short-term memory (STM) in pattern processor
        - Long-term memory (patterns in database)
        - Vector memory

        The caller resets the session's own state.

        Args:
            pattern_processor: Pattern processor to clear
            vector_processor: Vector processor to clear

        Raises:
            MemoryOperationError: If clearing fails

        WARNING: This operation cannot be undone and will delete all learned patterns.
        """
        try:
            # Clear pattern processor memory (includes database operations)
            pattern_processor.superkb.clear_all_memory()
            pattern_processor.clear_all_memory()

            # Clear vector processor memory
            vector_processor.clear_all_memory()

            logger.info("All memory cleared successfully (STM and LTM)")
        except KatoV2Exception:
            # A store that could not confirm the clear (StorageError, 503):
            # keep the typed error so the client learns the clear is safe to
            # repeat, instead of a bare 500.
            raise
        except Exception as e:
            raise MemoryOperationError(
                f"Failed to clear all memory: {str(e)}",
                memory_type="ALL",
                operation="clear"
            )

    # =========================================================================
    # TIME OPERATIONS (Pure functions)
    # =========================================================================

    @staticmethod
    def increment_time(current_time: int) -> int:
        """
        Increment time counter.

        Args:
            current_time: Current time value

        Returns:
            New time value (current_time + 1)
        """
        return current_time + 1

    # =========================================================================
    # EMOTIVES OPERATIONS (Pure functions)
    # =========================================================================

    @staticmethod
    def process_emotives(
        emotives_accumulator: list[dict[str, float]],
        new_emotives: dict[str, float]
    ) -> tuple[list[dict[str, float]], dict[str, float]]:
        """
        Process and accumulate emotives data.

        Args:
            emotives_accumulator: Current list of accumulated emotives
            new_emotives: New emotives to add

        Returns:
            Tuple of:
            - Updated emotives_accumulator (with new_emotives appended)
            - current_emotives (averaged over all accumulated emotives)

        Raises:
            MemoryOperationError: If processing fails
        """
        try:
            if not new_emotives:
                # No new emotives, return unchanged
                current_avg = average_emotives(emotives_accumulator) if emotives_accumulator else {}
                return emotives_accumulator, current_avg

            # Create new accumulator with new emotives appended
            new_accumulator = emotives_accumulator.copy()
            new_accumulator.append(new_emotives)

            # Calculate average of all accumulated emotives
            current_avg = average_emotives(new_accumulator)

            return new_accumulator, current_avg

        except Exception as e:
            raise MemoryOperationError(
                f"Failed to process emotives: {str(e)}",
                memory_type="STM",
                operation="process_emotives",
                context={"emotives_count": len(new_emotives) if new_emotives else 0}
            )

    # =========================================================================
    # METADATA OPERATIONS (Pure functions)
    # =========================================================================

    @staticmethod
    def process_metadata(
        metadata_accumulator: list[dict[str, Any]],
        new_metadata: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """
        Process and accumulate metadata.

        Args:
            metadata_accumulator: Current list of accumulated metadata
            new_metadata: New metadata to add

        Returns:
            Updated metadata_accumulator (with new_metadata appended)

        Raises:
            MemoryOperationError: If processing fails
        """
        try:
            if not new_metadata:
                # No new metadata, return unchanged
                return metadata_accumulator

            # Create new accumulator with new metadata appended
            new_accumulator = metadata_accumulator.copy()
            new_accumulator.append(new_metadata)

            return new_accumulator

        except Exception as e:
            raise MemoryOperationError(
                f"Failed to process metadata: {str(e)}",
                memory_type="STM",
                operation="process_metadata",
                context={"metadata_keys": len(new_metadata) if new_metadata else 0}
            )

    # =========================================================================
    # PERCEPT DATA OPERATIONS (Pure functions)
    # =========================================================================

    @staticmethod
    def build_percept_data(
        strings: list[str],
        vectors: list[list[float]],
        emotives: dict[str, float],
        path: list[str],
        metadata: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Build percept data dictionary from observation components.

        Args:
            strings: String observations
            vectors: Vector observations
            emotives: Emotional values
            path: Processing path
            metadata: Additional metadata

        Returns:
            Percept data dictionary
        """
        # Sort strings alphabetically (consistent with KATO's event sorting behavior)
        sorted_strings = sorted(strings) if strings else []

        return {
            'strings': sorted_strings,
            'vectors': vectors,
            'emotives': emotives,
            'path': path,
            'metadata': metadata
        }
