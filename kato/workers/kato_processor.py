# cimport cython
import logging
import os
from multiprocessing import cpu_count
from typing import TYPE_CHECKING, Optional

from kato import resolve_log_level
from kato.config.session_config import SessionConfiguration
from kato.config.settings import get_settings
from kato.storage.vector_staging import VectorStaging
from kato.workers.memory_manager import MemoryManager
from kato.workers.observation_processor import ObservationProcessor
from kato.workers.pattern_operations import PatternOperations
from kato.workers.pattern_processor import PatternProcessor, PredictionResult
from kato.workers.vector_processor import VectorProcessor

if TYPE_CHECKING:
    from kato.sessions.session_manager import SessionState

logger = logging.getLogger('kato.workers.kato-processor')
# Logger level will be set when first instance is created


class KatoProcessor:
    def __init__(self, name: str, processor_id: str, settings=None, **genome_manifest):
        '''Initialize KATO processor as a stateless execution engine.

        Configuration is now session-based only - no processor-level config state.
        All runtime config must be passed as parameters to observe() and get_predictions().
        '''
        # Accept settings via dependency injection, fallback to get_settings() for compatibility
        if settings is None:
            settings = get_settings()
        self.settings = settings

        # Configure logger level if not already set
        if logger.level == 0:  # Logger level not set
            logger.setLevel(resolve_log_level(settings.logging.log_level))

        self.id = processor_id
        self.name = name

        # Get service name from environment
        self.agent_name = os.environ.get('SERVICE_NAME', 'kato')
        logger.info(f" Starting KatoProcessor ID: {self.id}, Name: {self.name}")

        # Use all available processors for parallel searches
        self.procs_for_searches = int(cpu_count())

        # Create minimal manifest with only essential processor info
        minimal_manifest = {
            'name': self.name,
            'kb_id': self.id,
            # Use settings defaults for processor initialization
            'indexer_type': settings.processing.indexer_type,
            'sort': settings.processing.sort_symbols,
            'process_predictions': settings.processing.process_predictions,
            'max_pattern_length': settings.learning.max_pattern_length,
            'recall_threshold': settings.learning.recall_threshold,
            'max_predictions': settings.processing.max_predictions,
            'use_token_matching': settings.processing.use_token_matching,
            'stm_mode': settings.learning.stm_mode,
            'persistence': settings.learning.persistence,
            'rank_sort_algo': settings.processing.rank_sort_algo
        }

        self.vector_processor = VectorProcessor(self.procs_for_searches, **minimal_manifest)
        self.pattern_processor = PatternProcessor(settings=self.settings, **minimal_manifest)
        # Access collections directly from superkb (hybrid architecture)
        self.pattern_processor.patterns_kb = self.pattern_processor.superkb.patterns_kb
        self.predictions_kb = self.pattern_processor.superkb.predictions_kb
        # Observed vectors wait for their learn in Redis, which every worker
        # shares, under this node's key prefix.
        redis_writer = self.pattern_processor.superkb.redis_writer
        self.vector_processor.vector_staging = VectorStaging(
            redis_writer.client, redis_writer.kb_id
        )
        self.vector_processor.default_staging_ttl = settings.session.session_ttl

        # Mark components that need async initialization
        self._metrics_cache_initialized = False
        self.distributed_stm_manager = None
        self._async_initialization_pending = True


        # Initialize extracted modules
        self.memory_manager = MemoryManager(self.pattern_processor, self.vector_processor)
        self.pattern_operations = PatternOperations(
            self.pattern_processor, self.vector_processor,
            self.memory_manager
        )
        self.observation_processor = ObservationProcessor(
            self.vector_processor, self.pattern_processor,
            self.memory_manager, self.pattern_operations,
            self.pattern_processor.sort, self.pattern_processor.max_pattern_length,
            settings.processing.process_predictions
        )

        logger.info(f" {self.name}-{self.id} kato processor, ready!")
        return

    async def initialize_async_components(self):
        """
        Initialize async components after processor creation.
        Should be called once after processor instantiation.
        """
        if not self._async_initialization_pending:
            return  # Already initialized

        try:
            # Initialize metrics cache for pattern processor
            if not self._metrics_cache_initialized:
                await self.pattern_processor.initialize_metrics_cache()
                self._metrics_cache_initialized = True
                logger.info(f"Metrics cache initialized for processor {self.id}")
        except Exception as e:
            logger.warning(f"Failed to initialize metrics cache for processor {self.id}: {e}")

        try:
            # Initialize distributed STM if Redis is available
            from kato.storage.redis_streams import get_distributed_stm_manager
            self.distributed_stm_manager = await get_distributed_stm_manager(self.id)
            if self.distributed_stm_manager:
                logger.info(f"Distributed STM initialized for processor {self.id}")
            else:
                logger.info("Distributed STM not available - using local STM only")
        except Exception as e:
            logger.warning(f"Failed to initialize distributed STM for processor {self.id}: {e}")
            self.distributed_stm_manager = None

        self._async_initialization_pending = False
        logger.info(f"Async initialization completed for processor {self.id}")

    # __primitive_variables_reset__() removed - deprecated in stateless architecture
    # All variable resets now handled via SessionState initialization

    def _process_vectors_(self, vector_data):
        """Process vectors - delegates to observation processor"""
        return self.observation_processor.process_vectors(vector_data)

    def _process_emotives_(self, emotives):
        """Process emotives - delegates to observation processor"""
        self.observation_processor.process_emotives(emotives)
        self.current_emotives = self.memory_manager.current_emotives
        return

    def get_pattern(self, pattern_id):
        """Retrieve pattern information by pattern ID - delegates to pattern operations"""
        return self.pattern_operations.get_pattern(pattern_id)

    def get_pattern_count(self, flush: bool = True):
        """Count learned patterns in this node's LTM - delegates to pattern operations"""
        return self.pattern_operations.get_pattern_count(flush=flush)

    def get_vector(self, name):
        """Retrieve vector values - delegates to pattern operations"""
        return self.pattern_operations.get_vector(name)

    async def clear_stm(self):
        """
        Clear STM - delegates to memory manager.

        Note: In stateless architecture, this only clears processor-level temporary state.
        Session state (STM, emotives, predictions) is cleared separately via SessionState.
        """
        self.memory_manager.clear_stm()

        # Publish clear event to distributed STM if available
        if self.distributed_stm_manager:
            try:
                await self.distributed_stm_manager.clear_stm_distributed()
            except Exception as e:
                logger.warning(f"Failed to publish clear STM to distributed STM: {e}")
        return

    # -- distributed STM event log ------------------------------------------
    # Called by the endpoints only after the session save the event describes
    # has succeeded. Best effort: the log is a record, not the session state,
    # so a failed publish is logged and counted, never raised.

    async def publish_observed(self, observation: dict, result: dict, *, session_id: str,
                               stm_mode: Optional[str] = None) -> None:
        """Log an observation (and the auto-learn it triggered, if any)."""
        manager = self.distributed_stm_manager
        if not manager:
            return
        try:
            await manager.observe_distributed(
                observation, session_id=session_id, unique_id=result.get('unique_id'),
                symbols=result.get('symbols'))
            if result.get('auto_learned_pattern'):
                await manager.trigger_autolearn_distributed(
                    pattern_name=result.get('auto_learned_pattern'), session_id=session_id,
                    stm_mode=stm_mode, kept_events=len(result.get('stm') or []))
        except Exception as e:
            logger.warning(f"Failed to publish observation to distributed STM: {e}")

    async def publish_learned(self, *, session_id: str, pattern_name: Optional[str],
                              events_learned: int) -> None:
        """Log a learn from a session's STM."""
        if not self.distributed_stm_manager:
            return
        try:
            await self.distributed_stm_manager.learn_distributed(
                pattern_name=pattern_name, events_learned=events_learned, session_id=session_id)
        except Exception as e:
            logger.warning(f"Failed to publish learn to distributed STM: {e}")

    async def publish_cleared(self, *, session_id: str, scope: str = "stm") -> None:
        """Log a cleared STM. scope 'all' (clear-all) goes to stm:global only,
        because clear-all has just deleted the node's own stream."""
        if not self.distributed_stm_manager:
            return
        try:
            await self.distributed_stm_manager.clear_stm_distributed(
                session_id=session_id, scope=scope, global_only=(scope == "all"))
        except Exception as e:
            logger.warning(f"Failed to publish clear to distributed STM: {e}")

    def clear_all_memory(self):
        """Clear all memory - delegates to memory manager"""
        self.memory_manager.clear_all_memory(self.pattern_processor, self.vector_processor)
        self.predictions = []
        # Note: In stateless architecture, we don't maintain local state
        return

    async def learn(
        self,
        *,
        session_state: 'SessionState',
    ) -> str:
        """
        Learn a pattern from the session's STM and return its name.

        STATELESS: Takes session state, returns the pattern name.
        Does NOT mutate processor or session_state. Learning consumes the whole
        STM and the accumulated emotives and metadata; the caller applies that to
        the session with SessionState.apply_learn_result().

        Args:
            session_state: Current session state with STM to learn

        Returns:
            Name of the learned pattern, or an empty string if the STM held
            fewer than two symbols and nothing was stored.
        """
        stm = [list(event) for event in session_state.stm]
        return self.pattern_operations.learn_pattern_from(
            stm,
            session_state.emotives_accumulator,
            session_state.metadata_accumulator,
        )

    async def finalize_training(self) -> dict:
        """
        Post-training step: compute and store pattern-intrinsic metrics.

        Delegates to pattern_processor.finalize_training() which computes
        Shannon entropy and TF vectors for all patterns in this node's kb_id.

        Returns:
            Summary dict with patterns_processed, time_ms, and status.
        """
        return await self.pattern_processor.finalize_training()

    def delete_pattern(self, name):
        """Delete pattern - delegates to pattern operations"""
        return self.pattern_operations.delete_pattern(name)

    def update_pattern(self, name, frequency, emotives):
        """Update pattern - delegates to pattern operations"""
        return self.pattern_operations.update_pattern(name, frequency, emotives)

    async def observe(
        self,
        observation: dict,
        *,
        session_state: 'SessionState',
        config: SessionConfiguration
    ) -> dict:
        """
        Process incoming observations and return updated session state.

        STATELESS: Takes session state as input, returns new state as output.
        Does NOT mutate processor instance or session_state input.

        This is the main entry point for new sensory data. It handles:
        - String symbols (already in symbolic form)
        - Vectors (converted to symbols via vector processor)
        - Emotives (emotional/utility values)
        - Auto-learning when max_pattern_length is reached

        Args:
            observation: Observation data (strings, vectors, emotives, metadata)
            session_state: Current session state (SessionState from Redis)
            config: SessionConfiguration for session-specific behavior (REQUIRED)

        Returns:
            Dictionary with updated state:
            {
                'status': 'observed',
                'stm': list[list[str]],              # New STM
                'time': int,                         # New time
                'emotives_accumulator': list[dict],  # New emotives
                'metadata_accumulator': list[dict],  # New metadata
                'percept_data': dict,                # New percept
                'predictions': list,                 # New predictions
                'auto_learned_pattern': str | None,  # If auto-learn triggered
                'auto_learn_refused_pattern': str | None,  # Retired, so not learned
                'unique_id': str,
                'symbols': list[str],                # Combined symbols
                'instance_id': str
            }
        """
        # Per-request state: the session's STM and accumulators are handed to the
        # observation pipeline and the updated STM comes back. Nothing is loaded
        # into shared processor state, so concurrent requests on this processor
        # (other sessions on the same node) cannot interfere with each other.
        #
        # The accumulators are updated with this observation first, so that an
        # auto-learned pattern is stored with the session's emotives and metadata
        # including the event that triggered it -- the same as a manual learn.
        new_emotives_acc, new_current_emotives = MemoryManager.process_emotives(
            session_state.emotives_accumulator,
            observation.get('emotives', {})
        )
        new_metadata_acc = MemoryManager.process_metadata(
            session_state.metadata_accumulator,
            observation.get('metadata', {})
        )

        result = await self.observation_processor.process_observation(
            observation,
            config=config,
            stm=session_state.stm,
            emotives=new_emotives_acc,
            metadata=new_metadata_acc,
            vector_staging_ttl=session_state.ttl_seconds,
        )
        new_stm = result['stm']
        new_time = MemoryManager.increment_time(session_state.time)

        # Auto-learning consumed the STM, and with it the emotives and metadata
        # accumulated for the pattern: reset them, as a manual learn does.
        if result.get('auto_learn_triggered'):
            new_emotives_acc = []
            new_metadata_acc = []

        # Build percept data using stateless helper
        new_percept = MemoryManager.build_percept_data(
            strings=observation.get('strings', []),
            vectors=observation.get('vectors', []),
            emotives=new_current_emotives,
            path=result.get('path', []),
            metadata=observation.get('metadata', {})
        )

        # The distributed STM log is written by the caller, after the session
        # save this observation belongs to has succeeded (publish_observed);
        # publishing here logged observations whose save then failed.

        # Return new state (no mutation of inputs)
        new_state = {
            'status': 'observed',
            'stm': new_stm,
            'time': new_time,
            'emotives_accumulator': new_emotives_acc,
            'metadata_accumulator': new_metadata_acc,
            'percept_data': new_percept,
            'predictions': result.get('predictions', []),
            'auto_learned_pattern': result.get('auto_learned_pattern'),
            'auto_learn_refused_pattern': result.get('auto_learn_refused_pattern'),
            'unique_id': result.get('unique_id', observation.get('unique_id', '')),
            'symbols': result.get('symbols', []),
            'instance_id': self.id
        }
        # Request-local vector search diagnostics, present only when the
        # session opted in. Not persisted to session state.
        if 'vector_search' in result:
            new_state['vector_search'] = result['vector_search']
        return new_state

    async def get_predictions(
        self,
        *,
        session_state: 'SessionState',
        config: SessionConfiguration,
        unique_id: str = None
    ) -> PredictionResult:
        """
        Get predictions based on session STM.

        STATELESS: Takes session state, returns predictions.
        Does NOT mutate processor or session_state.

        If unique_id provided, retrieves stored predictions from database.
        Otherwise generates new predictions based on current STM.

        Args:
            session_state: Current session state
            config: Session configuration (recall threshold, max predictions, etc.)
            unique_id: Optional unique ID to retrieve stored predictions

        Returns:
            PredictionResult with the predictions, and the future potentials
            and chance posterior computed over their whole ensemble. Stored
            predictions carry neither, so a unique_id lookup returns an empty
            list and None for them.
        """
        if unique_id:
            # Retrieve stored predictions from database (no state needed)
            return PredictionResult(self.pattern_operations.get_predictions(unique_id), [])

        # Generate new predictions from the session's STM (no processor state involved)
        return await self.pattern_operations.get_predictions_with_config(
            stm=session_state.stm,
            config=config
        )

    def get_percept_data(self, session_state: 'SessionState' = None):
        """
        Return percept data from session state.

        Args:
            session_state: Optional session state containing percept data

        Returns:
            Percept data dict if session_state provided, empty dict otherwise
        """
        if session_state:
            return session_state.percept_data
        return {}

    def get_cognition_data(self, session_state: 'SessionState'):
        """
        Return cognition data from session state.

        Args:
            session_state: Session state containing cognition data

        Returns:
            Dictionary with cognition data including predictions, emotives, symbols, etc.
        """
        from itertools import chain

        # Extract symbols from current STM
        symbols = list(chain(*session_state.stm)) if session_state.stm else []

        # Get current emotives (last entry in accumulator)
        current_emotives = session_state.emotives_accumulator[-1] if session_state.emotives_accumulator else {}

        return {
            'predictions': [],  # Predictions managed by API layer, not processor
            'emotives': current_emotives,
            'symbols': symbols,
            'command': '',  # Command tracking removed in stateless architecture
            'metadata': {},
            'path': [],
            'strings': [],
            'vectors': [],
            'short_term_memory': list(session_state.stm)
        }

    # ========================================================================
    # v3.0 Session State Management Methods
    # ========================================================================

    def set_stm(self, stm):
        """
        Set the short-term memory to a specific state.
        Used for session isolation in v2.0.

        Args:
            stm: List of event lists representing the STM state
        """
        # Set the STM in the pattern processor which maintains the proper structure
        from collections import deque
        # Fix: Convert list to deque to maintain type consistency
        self.pattern_processor.STM = deque(stm) if stm else deque()
        return

    def set_emotives_accumulator(self, emotives_acc):
        """
        Set the emotives accumulator to a specific state.
        Used for session isolation in v2.0.

        Args:
            emotives_acc: List of emotive dictionaries
        """
        self.memory_manager.emotives_accumulator = emotives_acc.copy() if emotives_acc else []
        return

    def get_emotives_accumulator(self):
        """
        Get the current emotives accumulator state.
        Used for session persistence in v2.0.

        Returns:
            List of emotive dictionaries
        """
        return self.memory_manager.emotives_accumulator.copy() if hasattr(self.memory_manager, 'emotives_accumulator') else []

    def set_metadata_accumulator(self, metadata_acc):
        """
        Set the metadata accumulator to a specific state.
        Used for session isolation in v2.0.

        Args:
            metadata_acc: List of metadata dictionaries
        """
        self.memory_manager.metadata_accumulator = metadata_acc.copy() if metadata_acc else []
        return

    def get_metadata_accumulator(self):
        """
        Get the current metadata accumulator state.
        Used for session persistence in v2.0.

        Returns:
            List of metadata dictionaries
        """
        return self.memory_manager.metadata_accumulator.copy() if hasattr(self.memory_manager, 'metadata_accumulator') else []
