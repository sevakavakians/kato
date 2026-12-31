"""
Observation Processor for KATO
Handles processing of incoming observations including strings, vectors, and emotives.
Extracted from KatoProcessor for better modularity.
"""

import functools
import logging
from math import isfinite
from typing import Any

from kato.config.session_config import (
    DEFAULT_RETURN_VECTOR_SEARCH_RESULTS,
    DEFAULT_VECTOR_EVENT_MODE,
    DEFAULT_VECTOR_SEARCH_LIMIT,
)
from kato.exceptions import (
    KatoV2Exception,
    ObservationError,
    RetiredPatternError,
    StorageError,
    ValidationError,
    VectorDimensionError,
)
from kato.searches.pattern_search import run_in_thread

logger = logging.getLogger('kato.workers.observation_processor')


class ObservationProcessor:
    """
    Processes incoming observations for KATO.

    This class handles:
    - String symbol processing
    - Vector processing through vector processor
    - Emotives processing
    - Auto-learning triggers
    - Observation validation
    """

    def __init__(self, vector_processor, pattern_processor, memory_manager,
                 pattern_operations, sort_symbols, max_pattern_length, process_predictions=True):
        """
        Initialize observation processor with references to other components.

        Args:
            vector_processor: Reference to vector processor for vector operations
            pattern_processor: Reference to pattern processor for STM operations
            memory_manager: Reference to memory manager for state management
            pattern_operations: Reference to pattern operations for learning
            sort_symbols: Whether to sort symbols alphabetically
            max_pattern_length: Maximum pattern length for auto-learning
            process_predictions: Whether to compute predictions (default True)
        """
        self.vector_processor = vector_processor
        self.pattern_processor = pattern_processor
        self.memory_manager = memory_manager
        self.pattern_operations = pattern_operations

        # Get configuration passed in
        self.sort_symbols = sort_symbols
        self.max_pattern_length = max_pattern_length
        self.process_predictions = process_predictions

        # Processing lock for thread safety

        logger.debug("ObservationProcessor initialized")

    def validate_observation(self, data: dict[str, Any]) -> None:
        """
        Validate incoming observation data.

        Args:
            data: Observation data to validate

        Raises:
            ValidationError: If validation fails
        """
        # Check for required unique_id
        if 'unique_id' not in data or data['unique_id'] == '':
            raise ValidationError(
                message="Observation must include a non-empty unique_id",
                field_name="unique_id",
                field_value=data.get('unique_id'),
                validation_rule="Required non-empty string"
            )

        # Validate strings if present
        if 'strings' in data and data['strings'] is not None:
            if not isinstance(data['strings'], list):
                raise ValidationError(
                    message="Strings must be a list",
                    field_name="strings",
                    field_value=type(data['strings']).__name__,
                    validation_rule="Must be list type"
                )
            for i, s in enumerate(data['strings']):
                if not isinstance(s, str):
                    raise ValidationError(
                        message=f"String at index {i} must be a string",
                        field_name=f"strings[{i}]",
                        field_value=type(s).__name__,
                        validation_rule="Must be string type"
                    )

        # Validate vectors if present
        if 'vectors' in data and data['vectors'] is not None:
            if not isinstance(data['vectors'], list):
                raise ValidationError(
                    message="Vectors must be a list",
                    field_name="vectors",
                    field_value=type(data['vectors']).__name__,
                    validation_rule="Must be list type"
                )
            for i, vector in enumerate(data['vectors']):
                if not isinstance(vector, list):
                    raise ValidationError(
                        message=f"Vector at index {i} must be a list",
                        field_name=f"vectors[{i}]",
                        field_value=type(vector).__name__,
                        validation_rule="Must be list type"
                    )
                if not all(isinstance(v, (int, float)) for v in vector):
                    raise ValidationError(
                        message=f"Vector at index {i} must contain only numbers",
                        field_name=f"vectors[{i}]",
                        validation_rule="Must contain int or float values"
                    )
                if not all(isfinite(v) for v in vector):
                    # Qdrant can neither search for nor store one, so its learn
                    # could never succeed.
                    raise ValidationError(
                        message=f"Vector at index {i} holds NaN or an infinity",
                        field_name=f"vectors[{i}]",
                        validation_rule="Must contain finite numbers"
                    )

        # Validate emotives if present
        if 'emotives' in data and data['emotives'] is not None:
            if not isinstance(data['emotives'], dict):
                raise ValidationError(
                    message="Emotives must be a dictionary",
                    field_name="emotives",
                    field_value=type(data['emotives']).__name__,
                    validation_rule="Must be dict type"
                )
            for key, value in data['emotives'].items():
                if not isinstance(key, str):
                    raise ValidationError(
                        message="Emotive key must be a string",
                        field_name=f"emotives[{key}]",
                        field_value=type(key).__name__,
                        validation_rule="Key must be string type"
                    )
                if not isinstance(value, (int, float)):
                    raise ValidationError(
                        message=f"Emotive value for '{key}' must be a number",
                        field_name=f"emotives[{key}]",
                        field_value=type(value).__name__,
                        validation_rule="Value must be int or float"
                    )

        # Validate metadata if present
        if 'metadata' in data and data['metadata'] is not None:
            if not isinstance(data['metadata'], dict):
                raise ValidationError(
                    message="Metadata must be a dictionary",
                    field_name="metadata",
                    field_value=type(data['metadata']).__name__,
                    validation_rule="Must be dict type"
                )
            for key in data['metadata'].keys():
                if not isinstance(key, str):
                    raise ValidationError(
                        message="Metadata key must be a string",
                        field_name=f"metadata[{key}]",
                        field_value=type(key).__name__,
                        validation_rule="Key must be string type"
                    )

    async def process_vectors(
        self,
        vector_data: list[list[float]],
        vector_event_mode: str = DEFAULT_VECTOR_EVENT_MODE,
        vector_search_limit: int = DEFAULT_VECTOR_SEARCH_LIMIT,
        staging_ttl: int | None = None,
        sort: bool | None = None,
        include_search_results: bool = False,
    ) -> tuple[list[str], dict[str, Any] | None]:
        """
        Process vectors through vector processor to get symbolic representations.

        Args:
            vector_data: List of vector embeddings
            vector_event_mode: Whether vector events contain neighbors plus self or only self
            vector_search_limit: Maximum number of nearest vectors to retrieve
            staging_ttl: How long the vectors wait in staging for their learn
            sort: This request's sort_symbols, else the processor's
            include_search_results: Also return the request-local nearest-neighbor
                diagnostics (the session's return_vector_search_results)

        Returns:
            (symbols, diagnostics): the vector-derived symbols (e.g.
            ['VCTR|hash1', 'VCTR|hash2']), and the search diagnostics when
            include_search_results is set, else None

        Raises:
            VectorDimensionError: If vector dimensions are invalid
            StorageError: If Qdrant cannot give the node's dimension or the
                nearest vectors; nothing was staged or added to the STM
            ObservationError: If vector processing fails
        """
        try:
            if not vector_data:
                return [], ({} if include_search_results else None)

            options = {
                'vector_event_mode': vector_event_mode,
                'vector_search_limit': vector_search_limit,
                'staging_ttl': staging_ttl,
            }
            # Awaited: Qdrant is asked without holding the worker's event loop.
            symbols, diagnostics = await self.vector_processor.process_async(
                vector_data, include_search_results=bool(include_search_results), **options)

            # Sort if configured (this request's setting, else the processor's)
            if symbols and (self.sort_symbols if sort is None else sort):
                symbols.sort()

            logger.debug(f"Processed {len(vector_data)} vectors into {len(symbols)} symbols")
            return symbols, diagnostics

        except (VectorDimensionError, StorageError):
            raise  # a client error (400), and a store that cannot answer (503)
        except Exception as e:
            raise ObservationError(
                f"Failed to process vectors: {str(e)}",
                observation_data={"vector_count": len(vector_data)}
            )

    def process_strings(self, string_data: list[str], sort: bool | None = None) -> list[str]:
        """
        Process string symbols.

        Args:
            string_data: List of string symbols
            sort: Sort them; None uses the processor's default. Passed per
                request, because one processor serves every session of a node.

        Returns:
            Processed list of string symbols (possibly sorted)
        """
        if not string_data:
            return []

        # Copy to avoid modifying original
        symbols = string_data[:]

        # Sort if configured
        if symbols and (self.sort_symbols if sort is None else sort):
            symbols.sort()

        logger.debug(f"Processed {len(string_data)} string symbols")
        return symbols

    def process_emotives(self, emotives_data: dict[str, float]) -> None:
        """
        Process emotional/utility values.

        NOTE: This method is deprecated. Emotives processing now happens in KatoProcessor.observe()
        using MemoryManager.process_emotives() static method. Kept for backward compatibility.

        Args:
            emotives_data: Dictionary of emotive values
        """
        if emotives_data:
            logger.debug(f"Processed {len(emotives_data)} emotive dimensions")

    def process_metadata(self, metadata_data: dict[str, Any]) -> None:
        """
        Process pattern metadata.

        NOTE: This method is deprecated. Metadata processing now happens in KatoProcessor.observe()
        using MemoryManager.process_metadata() static method. Kept for backward compatibility.

        Args:
            metadata_data: Dictionary of metadata values
        """
        if metadata_data:
            logger.debug(f"Processed {len(metadata_data)} metadata keys")

    async def check_auto_learning(
        self,
        stm: list[list[str]],
        emotives: list[dict[str, float]],
        metadata: list[dict[str, Any]],
        max_pattern_length: int,
        stm_mode: str,
        persistence: int | None = None,
    ) -> tuple[str | None, list[list[str]], bool, str | None]:
        """
        Auto-learn from the given STM if it has reached max_pattern_length.

        Supports two modes:
        - CLEAR mode: learn the pattern and return an empty STM (original behavior)
        - ROLLING mode: learn the pattern and return the last N-1 events as the
          new STM, so the window keeps sliding

        If the pattern is retired on this node, nothing is learned, but the STM
        still moves on as its mode says. The caller did not ask for this learn;
        failing the observation instead would leave a stream unable to continue
        (CLEAR) or make it learn a window that never occurred (ROLLING). The
        refused name is returned so the response can report it.

        Stateless: operates on the STM it is given and returns the STM to keep.

        Args:
            stm: Current STM (events, oldest first)
            emotives: Emotives to store with an auto-learned pattern
            metadata: Metadata to store with an auto-learned pattern
            max_pattern_length: Maximum pattern length for auto-learning (0 = disabled)
            stm_mode: STM mode ('CLEAR' or 'ROLLING')
            persistence: The learned pattern's emotive window size; None, as
                observe passes, means the node's maximum

        Returns:
            (pattern name or None, STM after auto-learning, whether auto-learning
            fired, name of the retired pattern that was refused or None). The
            flag is True even when nothing was stored (a single-event STM, or a
            retired pattern), because the STM was consumed either way and the
            caller must reset the emotives and metadata accumulated for it.
        """
        logger.debug(f"check_auto_learning: max_pattern_length={max_pattern_length}")
        if max_pattern_length <= 0:
            logger.debug(f"Auto-learning disabled (max_pattern_length={max_pattern_length})")
            return None, stm, False, None

        stm_length = len(stm)

        # Normalize invalid modes to CLEAR
        if stm_mode not in ['CLEAR', 'ROLLING']:
            stm_mode = 'CLEAR'
        logger.debug(f"check_auto_learning: STM length={stm_length}, max={max_pattern_length}, mode={stm_mode}")

        if stm_length < max_pattern_length:
            return None, stm, False, None

        logger.debug(f"Auto-learning triggered: STM length {stm_length} >= "
                    f"max_pattern_length {max_pattern_length} (mode: {stm_mode})")

        # A single-event STM is "learned" for compatibility: nothing is stored
        # (patterns need two symbols) but the STM is cleared, as it always was.
        refused_pattern = None
        try:
            # The learn writes to Qdrant, ClickHouse and Redis: in a thread, so
            # a stalled store holds this request only (see KatoProcessor.learn).
            pattern_name = await run_in_thread(functools.partial(
                self.pattern_operations.learn_pattern_from,
                stm, emotives, metadata, persistence=persistence)) or None
        except RetiredPatternError as e:
            pattern_name = None
            refused_pattern = f"PTRN|{e.context['pattern_name']}"
            logger.info(f"Auto-learn skipped: {refused_pattern} is retired on this node")

        if stm_mode == 'ROLLING' and stm_length > 1:
            # ROLLING mode: keep the last N-1 events as the new window
            window_size = max_pattern_length - 1
            new_stm = stm[-window_size:] if len(stm) > window_size else stm[1:]
            logger.debug(f"ROLLING mode: keeping {len(new_stm)} events as the new window")
            return pattern_name, list(new_stm), True, refused_pattern

        return pattern_name, [], True, refused_pattern

    async def process_observation(
        self,
        data: dict[str, Any],
        config=None,
        *,
        stm: list[list[str]],
        emotives: list[dict[str, float]] | None = None,
        metadata: list[dict[str, Any]] | None = None,
        vector_staging_ttl: int | None = None,
    ) -> dict[str, Any]:
        """
        Process a complete observation including strings, vectors, and emotives.

        `vector_staging_ttl` is how long an observed vector waits in Redis for
        the learn that indexes it -- the session's TTL. Each observe extends the
        vectors already in the STM too, so a sequence observed for longer than
        that still has its first vectors when it is learned.

        This is the main entry point for processing observations. It:
        1. Validates the input data
        2. Processes vectors to get symbolic representations
        3. Processes string symbols
        4. Processes emotives
        5. Updates STM with combined symbols
        6. Triggers predictions
        7. Checks for auto-learning

        Args:
            data: Observation data containing:
                - unique_id: Unique identifier for the observation
                - strings: List of string symbols
                - vectors: List of vector embeddings
                - emotives: Dictionary of emotional values
                - path: Processing path (optional)
                - metadata: Additional metadata (optional)
            config: Optional SessionConfiguration for session-specific behavior

        Returns:
            Dictionary containing:
                - unique_id: The observation's unique ID
                - auto_learned_pattern: Pattern name if auto-learning occurred
                - symbols: Combined list of processed symbols
                - predictions: Generated predictions (if any)

        Raises:
            ObservationError: If observation processing fails
            ValidationError: If input validation fails
        """
        # Per-request state: the STM is the caller's (session) STM; this method
        # never touches the shared pattern_processor's own STM, so concurrent
        # requests on one processor cannot see each other's events and no lock
        # is needed.
        working_stm: list[list[str]] = [list(event) for event in stm]
        learn_emotives = list(emotives) if emotives else []
        learn_metadata = list(metadata) if metadata else []
        try:
            # Validate input
            self.validate_observation(data)

            # Extract config values (use provided config or fallback to instance defaults)
            max_pattern_length = config.max_pattern_length if config and config.max_pattern_length is not None else self.max_pattern_length
            process_predictions = config.process_predictions if config and config.process_predictions is not None else self.process_predictions
            stm_mode = config.stm_mode if config and config.stm_mode is not None else getattr(self.pattern_processor, 'stm_mode', 'CLEAR')
            unique_id = data['unique_id']
            string_data = data.get('strings', [])
            vector_data = data.get('vectors', [])
            emotives_data = data.get('emotives', {})
            metadata_data = data.get('metadata', {})

            # The node's sort_symbols, vector_event_mode and vector_search_limit
            # decide the symbols of the event, which are part of a learned
            # pattern's name, so every session of the node uses the node's
            # values. Read only when there are symbols to make, and passed to
            # the symbol processing below as arguments: one processor serves
            # every node session, so they must not be stored on the processor.
            sort_symbols = self.sort_symbols
            vector_event_mode = DEFAULT_VECTOR_EVENT_MODE
            vector_search_limit = DEFAULT_VECTOR_SEARCH_LIMIT
            if string_data or vector_data:
                # A ClickHouse read: in a thread, so a stalled ClickHouse holds
                # this request only, not every request of the worker.
                node = (await run_in_thread(self.pattern_processor.superkb.node_config))['values']
                sort_symbols = node['sort_symbols']
                vector_event_mode = node['vector_event_mode']
                vector_search_limit = node['vector_search_limit']
            configured_return_vector_search_results = getattr(
                config,
                'return_vector_search_results',
                None,
            )
            return_vector_search_results = (
                configured_return_vector_search_results
                if configured_return_vector_search_results is not None
                else DEFAULT_RETURN_VECTOR_SEARCH_RESULTS
            )

            # Add processing path
            if 'path' not in data:
                data['path'] = []
            # Get processor info from pattern processor's genome manifest
            processor_name = getattr(self.pattern_processor, 'name', 'kato')
            processor_id = getattr(self.pattern_processor, 'id', 'unknown')
            data['path'] += [f'{processor_name}-{processor_id}-process']

            # NOTE: percept_data, time, emotives, metadata are now handled in KatoProcessor.observe()
            # This processor only handles symbolic processing and predictions

            # Process different data types
            vector_search = None
            if vector_data:
                v_identified, vector_search = await self.process_vectors(
                    vector_data,
                    vector_event_mode=vector_event_mode,
                    vector_search_limit=vector_search_limit,
                    staging_ttl=vector_staging_ttl,
                    sort=sort_symbols,
                    include_search_results=bool(return_vector_search_results),
                )
            else:
                v_identified = []
            # The STM's earlier vectors wait in staging too; keep them alive.
            self.vector_processor.refresh_staged(working_stm, vector_staging_ttl)
            symbols = self.process_strings(string_data, sort=sort_symbols) if string_data else []

            if emotives_data:
                self.process_emotives(emotives_data)  # Deprecated, just logs

            if metadata_data:
                self.process_metadata(metadata_data)  # Deprecated, just logs

            # Combine all symbols
            combined_symbols = v_identified + symbols

            # Only trigger predictions if we have actual symbolic content
            predictions = []
            if vector_data or string_data:
                # Only trigger predictions if enabled
                # Add current symbols to STM
                if combined_symbols:
                    working_stm.append(list(combined_symbols))

                # Generate predictions ONLY if enabled
                if process_predictions:
                    predictions = await self.pattern_processor.predict_from(
                        working_stm, unique_id, trigger_predictions=process_predictions,
                        config=config,
                    )
                    logger.debug(f"Generated {len(predictions)} predictions (process_predictions=True)")
                else:
                    logger.debug("Skipping prediction computation (process_predictions=False)")

                # Check for auto-learning AFTER adding current event
                # Pass config values to check_auto_learning
                logger.debug(f"About to check auto-learning with max_pattern_length={max_pattern_length}")
                (auto_learned_pattern, working_stm, auto_learn_triggered,
                 auto_learn_refused_pattern) = await self.check_auto_learning(
                    working_stm,
                    learn_emotives,
                    learn_metadata,
                    max_pattern_length=max_pattern_length,
                    stm_mode=stm_mode,
                )
                logger.debug(f"Auto-learning result: {auto_learned_pattern}")
            else:
                logger.debug("No data to process, skipping auto-learning check")
                auto_learned_pattern = None
                auto_learn_triggered = False
                auto_learn_refused_pattern = None

            result = {
                'unique_id': unique_id,
                'auto_learned_pattern': auto_learned_pattern,
                'auto_learn_triggered': auto_learn_triggered,
                'auto_learn_refused_pattern': auto_learn_refused_pattern,
                'symbols': combined_symbols,
                'predictions': predictions,
                'stm': working_stm,
            }
            if vector_search is not None:
                result['vector_search'] = vector_search
            return result

        except (ValidationError, ObservationError, KatoV2Exception, VectorDimensionError):
            # Re-raise known exceptions. Typed KATO errors keep their status:
            # RetiredPatternError (409; caught by check_auto_learning today),
            # StorageError from an auto-learn whose metadata read failed (503,
            # nothing written), DataConsistencyError (500 with its recovery).
            # Wrapped into ObservationError they would all be a bare 500.
            raise
        except Exception as e:
            # Wrap unknown exceptions
            raise ObservationError(
                f"Failed to process observation: {str(e)}",
                observation_id=data.get('unique_id'),
                observation_data=data
            )
