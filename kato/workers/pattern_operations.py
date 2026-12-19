"""
Pattern Operations for KATO
Handles CRUD operations for patterns including learning, retrieval, update, and deletion.
Extracted from KatoProcessor for better modularity.
"""

import logging
from typing import Any

from kato.exceptions import (
    DataConsistencyError,
    KatoV2Exception,
    LearningError,
    PatternProcessingError,
    ResourceNotFoundError,
    RetiredPatternError,
    StorageError,
    ValidationError,
)
from kato.storage.identifiers import strip_pattern_prefix
from kato.workers.pattern_processor import PredictionResult

logger = logging.getLogger('kato.workers.pattern_operations')


class PatternOperations:
    """
    Manages pattern CRUD operations for KATO.

    This class handles:
    - Pattern learning and creation
    - Pattern retrieval by ID
    - Pattern updates (frequency, emotives)
    - Pattern deletion
    - Vector retrieval
    """

    def __init__(self, pattern_processor, vector_processor, memory_manager):
        """
        Initialize pattern operations with references to processors.

        Args:
            pattern_processor: Reference to pattern processor for pattern operations
            vector_processor: Reference to vector processor for vector operations
            memory_manager: Reference to memory manager for state management
        """
        self.pattern_processor = pattern_processor
        self.vector_processor = vector_processor
        self.memory_manager = memory_manager

        logger.debug("PatternOperations initialized")

    def learn_pattern_from(
        self,
        stm: list[list[str]],
        emotives: list[dict[str, float]],
        metadata: list[dict[str, Any]],
        persistence: int | None = None,
    ) -> str:
        """
        Learn a pattern from the given STM (per-request state; no processor STM involved).

        `persistence` overrides the emotive window the pattern keeps; None, as
        every learn from a session passes, means the node's maximum.

        Returns:
            Pattern name in format "PTRN|<hash>" if a pattern was created, "" if
            the STM held fewer than two symbols. A single event of two or more
            symbols is learned; see PatternProcessor.learn_from.

        Raises:
            LearningError: If pattern learning fails
        """
        try:
            # Index the staged vectors this STM names, before the pattern.
            self.vector_processor.learn_from(stm)
            name = self.pattern_processor.learn_from(stm, emotives, metadata, persistence=persistence)
            if name:
                logger.debug(f"Learned new pattern: PTRN|{name}")
                return f"PTRN|{name}"
            logger.debug(f"No pattern learned from {len(stm)} event(s)")
            return ""
        except (RetiredPatternError, StorageError, DataConsistencyError):
            # Not learning failures to re-wrap: a retired pattern (409, the
            # caller can un-retire it), a store that could not answer (503,
            # nothing written, retry), a consistency problem (500 with its
            # recovery). Wrapping them in LearningError would turn all three
            # into a bare 500, because LearningError is absent from the
            # handler's status map.
            raise
        except Exception as e:
            logger.error(f"Failed to learn pattern: {e}")
            raise LearningError(
                f"Failed to learn pattern: {str(e)}",
                stm_state=list(stm),
                auto_learn=False
            ) from e

    def get_pattern(self, pattern_id: str) -> dict[str, Any]:
        """
        Retrieve pattern information by pattern ID.

        Pattern IDs can be provided with or without the PTRN| prefix.
        Storage keys use the bare hash, so the prefix is stripped before the lookup.

        Args:
            pattern_id: Pattern ID (with or without PTRN| prefix)

        Returns:
            Dictionary containing:
                - status: 'okay' or 'error'
                - pattern: Pattern data if found
                - message: Error message if not found

        Raises:
            PatternProcessingError: If pattern retrieval fails
        """
        try:
            # Storage uses the bare hash
            clean_name = strip_pattern_prefix(pattern_id)

            pattern = self.pattern_processor.superkb.getPattern(clean_name)

            if pattern is not None:
                # Drop any _id field so the pattern serialises as JSON
                if '_id' in pattern:
                    pattern.pop('_id')

                # Add PTRN| prefix to name field for consistency
                if 'name' in pattern and not pattern['name'].startswith('PTRN|'):
                    pattern['name'] = f"PTRN|{pattern['name']}"

                # A retired pattern stays readable by name -- it has to be
                # inspectable before a purge and for an audit -- but the answer
                # says so. Predictions leave it out.
                redis_writer = self.pattern_processor.superkb.redis_writer
                pattern['retired'] = clean_name in redis_writer.get_retired_pattern_ids([clean_name])

                return {'status': 'okay', 'pattern': pattern}
            else:
                logger.warning(f"Pattern not found: {pattern_id}")
                return {
                    'status': 'error',
                    'message': f'Pattern {pattern_id} not found'
                }

        except KatoV2Exception:
            # A store that cannot answer is a 503 (StorageError); wrapped in
            # PatternProcessingError it became a 500.
            raise
        except Exception as e:
            raise PatternProcessingError(
                f"Failed to retrieve pattern {pattern_id}: {str(e)}",
                pattern_name=pattern_id
            )

    def delete_pattern(self, name: str) -> str:
        """
        Delete pattern with the given name from both RAM and database.

        Args:
            name: Pattern name (hash without PTRN| prefix)

        Returns:
            'deleted' on success

        Raises:
            ResourceNotFoundError: If pattern not found
            PatternProcessingError: If deletion fails
        """
        try:
            clean_name = strip_pattern_prefix(name)

            # Delete from pattern processor (RAM and DB)
            result = self.pattern_processor.delete_pattern(clean_name)

            logger.info(f"Deleted pattern: {name}")
            return result

        except Exception as e:
            if "Unable to find" in str(e):
                raise ResourceNotFoundError(
                    f"Pattern {name} not found",
                    resource_type="pattern",
                    resource_id=name
                )
            else:
                raise PatternProcessingError(
                    f"Failed to delete pattern {name}: {str(e)}",
                    pattern_name=name
                )

    def update_pattern(self, name: str, frequency: int | None = None,
                      emotives: dict[str, list[float]] | list[dict[str, float]] | None = None
                      ) -> dict[str, Any]:
        """
        Update the frequency and/or emotives of a pattern.

        Args:
            name: Pattern name (hash without PTRN| prefix)
            frequency: New frequency value (optional)
            emotives: New emotives values (optional)

        Returns:
            Updated pattern document

        Raises:
            ValidationError: If update parameters are invalid
            PatternProcessingError: If update fails
        """
        try:
            clean_name = strip_pattern_prefix(name)

            # Validate parameters
            if frequency is not None and frequency < 0:
                raise ValidationError(
                    message="Pattern frequency cannot be negative",
                    field_name="frequency",
                    field_value=frequency,
                    validation_rule="Must be >= 0"
                )

            # Update pattern
            result = self.pattern_processor.update_pattern(clean_name, frequency, emotives)

            logger.info(f"Updated pattern: {name} (frequency={frequency}, "
                       f"emotives={len(emotives) if emotives else 0} dimensions)")
            return result

        except (ValidationError, StorageError):
            raise
        except Exception as e:
            raise PatternProcessingError(
                f"Failed to update pattern {name}: {str(e)}",
                pattern_name=name
            )

    def get_predictions(self, unique_id: str) -> list[dict[str, Any]]:
        """
        Retrieve the predictions stored for one observation.

        Every observe that predicts stores its predictions under the
        observation's unique_id (with a TTL); this reads them back.

        Args:
            unique_id: The observation's unique ID

        Returns:
            List of prediction dictionaries (empty if none are stored)
        """
        predictions = list(self.pattern_processor.superkb.redis_writer.get_predictions(unique_id))

        # A stored snapshot may predate a retirement, so apply the barrier on the
        # way out rather than trusting what was cached.
        return self.pattern_processor.filter_retired_predictions(predictions)

    async def get_predictions_with_config(self, stm: list, config) -> PredictionResult:
        """
        Generate predictions with session-specific configuration.

        This is the config-as-parameter version that doesn't mutate processor state.

        Args:
            stm: Short-term memory state
            config: SessionConfiguration with prediction parameters

        Returns:
            PredictionResult with the predictions, their future potentials
            and the chance posterior
        """
        # Pass config directly to pattern processor's get_predictions_async
        return await self.pattern_processor.get_predictions_async(stm, config=config)

    def get_pattern_count(self, flush: bool = True) -> int:
        """
        Get the total count of patterns in the database.

        Args:
            flush: Drain pending ClickHouse writes first. Required for
                read-your-writes: patterns are inserted with
                wait_for_async_insert=0, so recently learned rows sit in the
                server-side async_insert buffer (~200ms) and are not yet
                queryable. Pass False for pollers tolerating a stale count.

        Returns:
            Number of patterns in database

        Raises:
            StorageError: ClickHouse could not answer (503). A failed count
                used to be 0, indistinguishable from a node with no patterns.
        """
        try:
            if flush:
                writer = self.pattern_processor.superkb.clickhouse_writer
                writer.flush_if_pending()
                writer.flush_async_insert_queue()
            count = self.pattern_processor.superkb.clickhouse_writer.count_patterns(strict=True)
            logger.debug(f"Pattern count: {count}")
            return count
        except KatoV2Exception:
            raise
        except Exception as e:
            logger.error(f"Failed to get pattern count: {str(e)}")
            kb_id = self.pattern_processor.superkb.id
            raise StorageError(
                storage_type="clickhouse", operation="count patterns_data", resource_id=kb_id,
                message=f"Could not count the patterns of {kb_id}: {e}",
            ) from e
