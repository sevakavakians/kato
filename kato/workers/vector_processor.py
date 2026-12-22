import logging
from functools import reduce
from math import isfinite
from os import environ
from typing import Any

from numpy import array

from kato import resolve_log_level
from kato.config.session_config import (
    DEFAULT_VECTOR_EVENT_MODE,
    DEFAULT_VECTOR_SEARCH_LIMIT,
    MAX_VECTOR_DIMENSION,
    MAX_VECTOR_SEARCH_LIMIT,
    VALID_VECTOR_EVENT_MODES,
    VECTOR_EVENT_MODE_SELF_ONLY,
)
from kato.exceptions import StorageError
from kato.representations.vector_object import VectorObject
from kato.searches.vector_search_engine import VectorIndexer
from kato.storage.vector_staging import vector_names_in

# Used when no session TTL is passed down: the default session lifetime.
DEFAULT_STAGING_TTL_SECONDS = 3600

logger = logging.getLogger('kato.vector_processor')
logger.setLevel(resolve_log_level(environ.get('LOG_LEVEL', 'INFO')))
logger.info('logging initiated')


class VectorProcessor:
    """
    Processes percept VectorObjects to determine the object representations.
    Uses modern Vector Indexer with Qdrant backend.
    """
    def __init__(self, procs_for_searches, **kwargs):
        logger.debug("Starting VectorProcessor...")
        self.name = "VectorProcessor"
        self.kb_id = kwargs["kb_id"]
        self.procs_for_searches = procs_for_searches
        self.initialize_vector_searcher()
        # Observed vectors wait for their learn in Redis, not on this instance.
        # The processor is shared by every session on the node and each worker
        # has its own, so an in-memory list reached Qdrant only when the learn
        # landed on the worker that took the observe -- and then in whichever
        # session learned next there. Set by KatoProcessor, which owns the
        # Redis client. See kato/storage/vector_staging.py.
        self.vector_staging = kwargs.get("vector_staging")
        self.default_staging_ttl = DEFAULT_STAGING_TTL_SECONDS
        logger.debug("VectorProcessor ready!")
        return

    def clear_all_memory(self):
        logger.debug("In VectorProcessor clear all memory")
        # Staged vectors live under the node's Redis prefix, which clear-all
        # deletes with the rest of the node's keys.
        # Delete the node's vectors from Qdrant. Rebuilding the indexer
        # below only drops in-process state; without this, nearest-neighbour
        # search kept returning pre-clear vectors after a clear-all.
        # Raises on failure, so clear-all cannot report success over them.
        self.vector_indexer.clear_all_vectors()
        self.vector_indexer.clearPatternsFromRAM()
        self.round_robin_index = 0
        logger.debug("about to reset VectorIndexer")
        # Pass kb_id (processor_id) for Qdrant collection isolation
        self.vector_indexer = VectorIndexer(self.procs_for_searches, processor_id=self.kb_id)
        return

    def clear_stm(self):
        # Nothing to do: staged vectors are not owned by an STM. They are
        # content-addressed and shared by any session that observed them, and
        # expire on their own if no learn picks them up.
        return

    def learn_from(self, stm) -> None:
        """Index the staged vectors that the STM being learned names.

        Only those, and only from staging: a vector observed by another session,
        or in an event this STM no longer holds, is not this learn's to index.
        Nearest-neighbour symbols are already in Qdrant and are not staged.

        The learn indexes its vectors before anything else is written, so a
        vector Qdrant does not store stops it with a StorageError (503):
        nothing is learned, the session keeps its STM, and the vector stays
        staged, so the retry indexes it. The same holds when Qdrant cannot say
        which vectors it already holds. One that is neither staged nor indexed
        -- its staging expired before the learn -- cannot be recovered by a
        retry: it is logged as an error, and the pattern is learned with that
        symbol having no vector behind it.

        Raises:
            StorageError: Qdrant did not store a staged vector, or could not
                be asked which vectors it holds.
        """
        names = vector_names_in(stm)
        if not names:
            return
        staging = self._require_staging()

        staged = staging.fetch(names)
        if staged:
            try:
                failed = set(self.vector_indexer.assignNewlyLearnedToWorkers(
                    list(staged.values())
                ) or [])
            except Exception as error:
                failed = set(staged)
                logger.error(f"Indexing {len(staged)} vector(s) in Qdrant failed: {type(error).__name__}: {error}")
            staging.discard([name for name in staged if name not in failed])
            if failed:
                raise StorageError(
                    storage_type="qdrant",
                    operation="index_vectors",
                    message=(f"Qdrant did not store {len(failed)} of this learn's {len(staged)} "
                             f"vector(s), so nothing was learned. They stay staged: retry the learn."),
                    context={"vectors_not_stored": sorted(failed)[:10]},
                )

        unstaged = [name for name in names if name not in staged]
        if unstaged:
            try:
                indexed = set(self.vector_indexer.existing_names(unstaged))
            except Exception as error:
                raise StorageError(
                    storage_type="qdrant",
                    operation="check_vectors",
                    message=(f"Qdrant could not say which of this learn's {len(unstaged)} vector(s) "
                             f"it holds, so nothing was learned: retry the learn."),
                ) from error
            missing = set(unstaged) - indexed
            if missing:
                logger.error(
                    f"{len(missing)} vector(s) named in the learned STM are neither "
                    f"staged nor indexed, so similarity search will not find them: "
                    f"their staging expired before the learn. "
                    f"Names: {sorted(missing)[:10]}"
                )

    def learn(self, stm=None):
        """Legacy entry point; see learn_from."""
        self.learn_from(stm or [])

    def refresh_staged(self, stm, ttl_seconds=None) -> None:
        """Keep the staged vectors of a live STM from expiring before its learn."""
        if self.vector_staging is None:
            return
        names = vector_names_in(stm)
        if names:
            self.vector_staging.refresh(names, ttl_seconds or self.default_staging_ttl)

    def _require_staging(self):
        if self.vector_staging is None:
            raise RuntimeError(
                "VectorProcessor has no vector staging store; observed vectors "
                "cannot reach Qdrant"
            )
        return self.vector_staging

    def _stage(self, percept_vector, staging_ttl) -> None:
        self._require_staging().stage(
            percept_vector, staging_ttl or self.default_staging_ttl
        )

    def initialize_vector_searcher(self):
        self.round_robin_index = 0
        # Pass kb_id (processor_id) for Qdrant collection isolation
        self.vector_indexer = VectorIndexer(self.procs_for_searches, processor_id=self.kb_id)

    def process(
        self,
        vector_data,
        vector_event_mode=DEFAULT_VECTOR_EVENT_MODE,
        vector_search_limit=DEFAULT_VECTOR_SEARCH_LIMIT,
        staging_ttl=None,
    ):
        symbols, _ = self._process(
            vector_data,
            vector_event_mode=vector_event_mode,
            vector_search_limit=vector_search_limit,
            include_search_results=False,
            staging_ttl=staging_ttl,
        )
        return symbols

    def process_with_diagnostics(
        self,
        vector_data,
        vector_event_mode=DEFAULT_VECTOR_EVENT_MODE,
        vector_search_limit=DEFAULT_VECTOR_SEARCH_LIMIT,
        staging_ttl=None,
    ) -> tuple[list[str], dict[str, Any]]:
        """Process vectors and return request-local nearest-neighbor diagnostics."""
        return self._process(
            vector_data,
            vector_event_mode=vector_event_mode,
            vector_search_limit=vector_search_limit,
            include_search_results=True,
            staging_ttl=staging_ttl,
        )

    def _process(
        self,
        vector_data,
        *,
        vector_event_mode,
        vector_search_limit,
        include_search_results,
        staging_ttl=None,
    ):
        """The vector symbols of one observation, asking Qdrant synchronously.

        For a caller without an event loop. The observe path uses
        _process_async, which awaits Qdrant instead of blocking its worker.
        """
        self._check_options(vector_event_mode, vector_search_limit)
        dimension = self._observed_dimension(vector_data)
        if dimension is not None:
            self._check_against_node(dimension, self.vector_indexer.expected_dimension())
        percept_vector = self._percept(vector_data)
        if vector_event_mode == VECTOR_EVENT_MODE_SELF_ONLY:
            return self._self_only(percept_vector, vector_search_limit, include_search_results, staging_ttl)

        search_results = None
        if include_search_results:
            search_results = self.vector_indexer.findNearestResults(
                percept_vector,
                k=vector_search_limit,
            )
            nearest_vectors = [str(result.id) for result in search_results]
        elif vector_search_limit == DEFAULT_VECTOR_SEARCH_LIMIT:
            # Keep the existing default call shape for compatibility.
            nearest_vectors = self.vector_indexer.findNearestPoints(percept_vector)
        else:
            nearest_vectors = self.vector_indexer.findNearestPoints(
                percept_vector,
                k=vector_search_limit,
            )
        return self._with_neighbours(percept_vector, nearest_vectors, search_results,
                                     vector_search_limit, include_search_results, staging_ttl)

    async def _process_async(
        self,
        vector_data,
        *,
        vector_event_mode,
        vector_search_limit,
        include_search_results,
        staging_ttl=None,
    ):
        """_process for the observe path: Qdrant is awaited, never waited for.

        The node's dimension and the nearest vectors are asked of Qdrant
        through the store's async calls, which run the client on an executor,
        so a stalled Qdrant holds this request only, not the worker's event
        loop and every other request on it.
        """
        self._check_options(vector_event_mode, vector_search_limit)
        dimension = self._observed_dimension(vector_data)
        if dimension is not None:
            self._check_against_node(dimension, await self.vector_indexer.expected_dimension_async())
        percept_vector = self._percept(vector_data)
        if vector_event_mode == VECTOR_EVENT_MODE_SELF_ONLY:
            return self._self_only(percept_vector, vector_search_limit, include_search_results, staging_ttl)

        search_results = await self.vector_indexer.find_nearest_results_async(
            percept_vector, k=vector_search_limit)
        nearest_vectors = [str(result.id) for result in search_results]
        return self._with_neighbours(percept_vector, nearest_vectors,
                                     search_results if include_search_results else None,
                                     vector_search_limit, include_search_results, staging_ttl)

    async def process_async(
        self,
        vector_data,
        vector_event_mode=DEFAULT_VECTOR_EVENT_MODE,
        vector_search_limit=DEFAULT_VECTOR_SEARCH_LIMIT,
        staging_ttl=None,
        include_search_results=False,
    ) -> tuple[list[str], dict[str, Any] | None]:
        """process / process_with_diagnostics, awaiting Qdrant: (symbols, diagnostics)."""
        return await self._process_async(
            vector_data,
            vector_event_mode=vector_event_mode,
            vector_search_limit=vector_search_limit,
            include_search_results=include_search_results,
            staging_ttl=staging_ttl,
        )

    @staticmethod
    def _check_options(vector_event_mode, vector_search_limit) -> None:
        if vector_event_mode not in VALID_VECTOR_EVENT_MODES:
            raise ValueError(f"Invalid vector_event_mode: {vector_event_mode}")
        if (isinstance(vector_search_limit, bool) or
                not isinstance(vector_search_limit, int) or
                not 1 <= vector_search_limit <= MAX_VECTOR_SEARCH_LIMIT):
            raise ValueError(f"Invalid vector_search_limit: {vector_search_limit}")

    @staticmethod
    def _percept(vector_data) -> VectorObject:
        """The observation's vectors summed into one percept vector."""
        logger.debug(vector_data)
        # Convert list of lists to numpy arrays
        vector_data = [array(v) for v in vector_data]
        logger.debug(vector_data)
        percept_vector = reduce(lambda x,y: x+y, vector_data)
        logger.debug(percept_vector)
        percept_vector = VectorObject(percept_vector)
        logger.debug(percept_vector)
        return percept_vector

    def _self_only(self, percept_vector, vector_search_limit, include_search_results, staging_ttl):
        self._stage(percept_vector, staging_ttl)
        diagnostics = self._build_diagnostics(
            percept_vector,
            vector_search_limit,
            [],
            search_performed=False,
        ) if include_search_results else None
        return [percept_vector.name], diagnostics

    def _with_neighbours(self, percept_vector, nearest_vectors, search_results,
                         vector_search_limit, include_search_results, staging_ttl):
        """Stage the percept and name the event's vector symbols."""
        self._stage(percept_vector, staging_ttl)
        if nearest_vectors:
            if percept_vector.name not in nearest_vectors:
                nearest_vectors += [percept_vector.name]
            # sorted(), not list(): set iteration order over strings varies
            # with PYTHONHASHSEED, and these symbols feed the learned
            # pattern's SHA1. Downstream sorting is conditional on
            # sort_symbols, which character-level matching turns off.
            symbols = sorted(set(nearest_vectors))
        else:
            symbols = [percept_vector.name]

        diagnostics = self._build_diagnostics(
            percept_vector,
            vector_search_limit,
            search_results or [],
            search_performed=True,
        ) if include_search_results else None
        return symbols, diagnostics

    def _check_dimensions(self, vector_data) -> None:
        """Reject vectors whose dimension cannot be used, before anything is staged.

        A vector has 1 to MAX_VECTOR_DIMENSION numbers: Qdrant can store no
        other. The observe endpoints refuse other sizes first (422); this
        refuses them for direct callers, before they can set the node's
        dimension. The vectors of one observation are summed into one percept
        vector, so they must have one dimension; and it must be the node's.

        The node's dimension is its Qdrant collection's once the first learn
        has created it, and until then the one recorded in Redis by the first
        vector observed on the node (VectorStaging.node_dimension): the first
        vector sent sets it, on every worker. Unchecked, a mixed observation
        failed on numpy broadcasting (500), and a vector of a second dimension
        observed before the first learn was accepted and then never stored.

        Raises:
            VectorDimensionError: mapped to 400 by the observe endpoints.
        """
        dimension = self._observed_dimension(vector_data)
        if dimension is not None:
            self._check_against_node(dimension, self.vector_indexer.expected_dimension())

    @staticmethod
    def _observed_dimension(vector_data) -> int | None:
        """The one dimension of an observation's vectors (None for none);
        raises VectorDimensionError for sizes Qdrant cannot store or a mix."""
        from kato.exceptions import VectorDimensionError

        dims = sorted({len(v) for v in vector_data})
        outside = [d for d in dims if not 1 <= d <= MAX_VECTOR_DIMENSION]
        if outside:
            raise VectorDimensionError(
                message=(f"A vector must have 1 to {MAX_VECTOR_DIMENSION} dimensions; "
                         f"got {outside[0]}"),
                expected_dim=None, actual_dim=outside[0])
        if len(dims) > 1:
            raise VectorDimensionError(
                message=(f"Vectors in one observation must have one dimension; "
                         f"got dimensions {dims}"),
                expected_dim=dims[0], actual_dim=dims[-1])
        return dims[0] if dims else None

    def _check_against_node(self, dimension: int, expected: int | None) -> None:
        """Raise unless `dimension` is the node's: its collection's
        (`expected`), or before the first learn the one Redis recorded."""
        from kato.exceptions import VectorDimensionError

        if expected is None:
            expected = self._require_staging().node_dimension(dimension)
        if dimension != expected:
            raise VectorDimensionError(
                message=(f"Vector dimension mismatch: this node's vectors have {expected} "
                         f"dimensions, got {dimension}"),
                expected_dim=expected, actual_dim=dimension)

    def _build_diagnostics(
        self,
        percept_vector: VectorObject,
        vector_search_limit: int,
        search_results: list,
        *,
        search_performed: bool,
    ) -> dict[str, Any]:
        metric = self._vector_metric()
        matches = []
        seen_ids = set()

        for result in search_results:
            vctr_id = str(result.id)
            if vctr_id in seen_ids:
                continue
            seen_ids.add(vctr_id)
            raw_score = float(result.score)
            if not isfinite(raw_score):
                # Report the anomaly rather than raising. Diagnostics are an
                # opt-in extra on the observe response; a score the store cannot
                # express must not turn a successful observation into a 500.
                logger.warning(
                    "Non-finite vector search score for %s; reporting null", vctr_id
                )
                raw_score = None
            matches.append({
                'vctr_id': vctr_id,
                'rank': len(matches) + 1,
                'raw_score': raw_score,
                'source': 'vector_index',
            })

        if search_performed and percept_vector.name not in seen_ids:
            matches.append({
                'vctr_id': percept_vector.name,
                'rank': len(matches) + 1,
                'raw_score': None,
                'source': 'self_appended',
            })

        return {
            'query_vctr_id': percept_vector.name,
            'requested_limit': vector_search_limit,
            'search_performed': search_performed,
            'metric': metric,
            'score_direction': self._score_direction(metric),
            'matches': matches,
        }

    def _vector_metric(self) -> str:
        engine = getattr(self.vector_indexer, 'engine', None)
        config = getattr(engine, 'config', None)
        return str(getattr(config, 'similarity_metric', 'unknown'))

    @staticmethod
    def _score_direction(metric: str) -> str:
        if metric in {'euclidean', 'manhattan'}:
            return 'lower_is_better'
        if metric in {'cosine', 'dot'}:
            return 'higher_is_better'
        return 'unknown'
