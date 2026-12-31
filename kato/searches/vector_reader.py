"""Read-only access to a node's vectors: one by name, a page, a count, the nearest.

Nothing here writes: no STM, no staging, no node dimension, no collection. A
store that cannot answer raises StorageError (503), so "none" always means none.

Two kinds of vector have a name in KATO:

- **learned**: indexed in the node's Qdrant collection by a learn. These are
  what an observation is compared with, and all that a list, a count and a
  search cover.
- **observed**: waiting in Redis for its learn (kato/storage/vector_staging.py).
  Its name is already in some session's STM, so it can be read by name.
"""

import logging
from dataclasses import dataclass, field

import numpy as np

from kato.exceptions import StorageError, ValidationError, VectorDimensionError
from kato.representations.vector_object import vector_name
from kato.searches.pattern_search import run_in_thread
from kato.searches.vector_search_engine import (
    VALUES_PAYLOAD_KEY,
    VCTR_PAYLOAD_KEY,
    VectorSearchEngine,
    _vctr_name_to_qdrant_id,
    decode_values,
)
from kato.storage.vector_staging import VCTR_PREFIX, VectorStaging
from kato.storage.vector_store_interface import VectorSearchResult

logger = logging.getLogger('kato.searches.vector_reader')

# The most vectors one response holds.
MAX_VECTORS_PER_RESPONSE = 1000

# The most vectors at one distance that an exact search puts in name order when
# they do not all fit in its answer.
MAX_TIED_VECTORS = 10_000

# Metrics whose score is a distance (lower is nearer).
DISTANCE_METRICS = ('euclidean', 'manhattan')


@dataclass
class StoredVector:
    """One vector. `values` is None when it was not asked for."""
    name: str
    state: str = 'learned'
    values: list[float] | None = None
    precision: str | None = None       # float64: exactly what was observed; float32: as Qdrant keeps it
    normalized: bool | None = None     # True: scaled to unit length by Qdrant (cosine, float32 only)


@dataclass
class NearVector:
    rank: int
    score: float
    distance: float | None
    vector: StoredVector


@dataclass
class Nearest:
    metric: str
    exact: bool
    truncated: bool
    matches: list[NearVector] = field(default_factory=list)


def canonical_vector_name(name: str) -> str:
    """`name` with its VCTR| prefix, which may be left out."""
    return name if name.startswith(VCTR_PREFIX) else VCTR_PREFIX + name


def distance_of(metric: str, score: float) -> float | None:
    """A Qdrant score as a distance: itself for euclidean and manhattan,
    1 - cosine similarity for cosine, None for dot, which is not a distance.

    1 - similarity is rounded to 7 decimals, the precision of the float32
    score, so a similarity of 0.7 is at 0.3 and not at 0.30000000000000004.
    """
    if metric in DISTANCE_METRICS:
        return score
    if metric == 'cosine':
        return max(round(1.0 - score, 7), 0.0)
    return None


def _threshold_beyond(metric: str, score: float) -> float | None:
    """A Qdrant score_threshold that keeps every point at `score`.

    Qdrant leaves out scores equal to its threshold and compares in float32,
    so the threshold is set a little beyond; the caller drops what is too far.
    """
    margin = 1e-6 + abs(score) * 1e-5
    threshold = score + margin if metric in DISTANCE_METRICS else score - margin
    return threshold if abs(threshold) < float(np.finfo(np.float32).max) else None


class VectorReader:
    """Reads one node's vectors. Built per request; holds no state of its own."""

    def __init__(self, engine: VectorSearchEngine, staging: VectorStaging | None):
        self.engine = engine
        self.store = engine.store
        self.collection = engine.collection_name
        self.metric = str(engine.config.similarity_metric)
        self.staging = staging

    async def get(self, name: str) -> StoredVector | None:
        """The vector called `name`, learned or observed; None if the node has neither."""
        name = canonical_vector_name(name)
        found = await self.store.read_points(self.collection, [_vctr_name_to_qdrant_id(name)])
        if found:
            return self._stored(found[0], include_values=True)
        if self.staging is None:
            return None
        staged = await self._ask_staging("read_staged_vector", self.staging.fetch, [name])
        if name not in staged:
            return None
        return StoredVector(name=name, state='observed', precision='float64', normalized=False,
                            values=np.asarray(staged[name].vector, dtype='<f8').tolist())

    async def count(self) -> int:
        """How many vectors the node has learned."""
        return await self.store.read_count(self.collection)

    async def page(self, *, limit: int, cursor: str | None = None,
                   include_values: bool = False) -> tuple[list[StoredVector], str | None]:
        """Up to `limit` learned vectors from `cursor` on, and the next cursor.

        The order is the point IDs', which come from the names: fixed, whatever
        order the vectors were learned in.
        """
        points, following = await self.store.read_page(
            self.collection, limit=limit, offset=cursor,
            with_vectors=include_values, payload_fields=self._fields(include_values))
        return [self._stored(point, include_values) for point in points], following

    async def nearest(self, vector: list[float], *, limit: int | None = None, max_distance: float | None = None,
                      exact: bool = False, include_values: bool = False) -> Nearest:
        """The learned vectors nearest to `vector`, nearest first; equal scores in name order.

        Args:
            vector: The query. Not stored, not named into any event.
            limit: How many at most.
            max_distance: Only vectors at this distance or nearer.
            exact: Compare with every vector. Otherwise Qdrant chooses, as it
                does for an observation, and may use its approximate index on
                a large node. A search without `limit` is always exact: "all
                within this distance" has to be all of them.

        At least one of `limit` and `max_distance` is required.

        Raises:
            ValidationError: neither bound given, or max_distance under the dot metric.
            VectorDimensionError: `vector` is not of the node's dimension.
            StorageError: a store could not answer.
        """
        if limit is None and max_distance is None:
            raise ValidationError(message="Give limit, max_distance or both",
                                  field_name="limit", validation_rule="limit or max_distance is required")
        if max_distance is not None and distance_of(self.metric, 0.0) is None:
            raise ValidationError(
                message=f"max_distance cannot be used with the {self.metric} metric, whose score is not a distance; "
                        f"use limit",
                field_name="max_distance", field_value=max_distance)
        await self._check_dimension(len(vector))

        exact = exact or limit is None
        wanted = MAX_VECTORS_PER_RESPONSE if limit is None else limit
        query = np.asarray(vector, dtype=float)
        threshold = None
        if max_distance is not None:
            farthest = max_distance if self.metric in DISTANCE_METRICS else 1.0 - max_distance
            threshold = _threshold_beyond(self.metric, farthest)

        async def ask(count: int, beyond: float | None) -> list[VectorSearchResult]:
            points = await self.store.read_nearest(
                self.collection, query, limit=count, score_threshold=beyond, exact=exact,
                with_vectors=False, payload_fields=[VCTR_PAYLOAD_KEY])
            if max_distance is not None:
                points = [p for p in points if distance_of(self.metric, p.score) <= max_distance]
            return points

        # One more than wanted, to see whether the answer was cut: but not for
        # the plain search, which must ask exactly what an observe asks.
        look_ahead = 1 if exact or max_distance is not None else 0
        points = await ask(wanted + look_ahead, threshold)
        cut = len(points) > wanted
        if exact and cut and points[wanted].score == points[wanted - 1].score:
            # The cut falls between vectors at one distance. Qdrant returns any
            # of them; take them in name order instead.
            points = await ask(MAX_TIED_VECTORS, _threshold_beyond(self.metric, points[wanted].score))

        nearer_first = 1 if self.metric in DISTANCE_METRICS else -1
        points.sort(key=lambda p: (nearer_first * p.score, self._name(p)))
        points = points[:wanted]
        vectors = {self._name(p): self._stored(p, include_values=False) for p in points}
        if include_values and points:
            full = await self.store.read_points(self.collection, [p.id for p in points])
            vectors.update({self._name(p): self._stored(p, include_values=True) for p in full})

        return Nearest(
            metric=self.metric, exact=exact, truncated=bool(cut and max_distance is not None),
            matches=[NearVector(rank=i, score=p.score, distance=distance_of(self.metric, p.score),
                                vector=vectors[self._name(p)])
                     for i, p in enumerate(points, start=1)])

    async def _check_dimension(self, dimension: int) -> None:
        """Refuse a query that is not of the node's dimension. Unlike an
        observation, a search never sets it."""
        expected = await self.store.read_dimension(self.collection)
        if expected is None and self.staging is not None:
            expected = await self._ask_staging("read_vector_dimension", self.staging.recorded_dimension)
        if expected is not None and dimension != expected:
            raise VectorDimensionError(
                message=f"Vector dimension mismatch: this node's vectors have {expected} dimensions, got {dimension}",
                expected_dim=expected, actual_dim=dimension)

    async def _ask_staging(self, operation: str, func, *args):
        try:
            return await run_in_thread(func, *args)
        except Exception as e:
            raise StorageError(storage_type="redis", operation=operation, resource_id=self.staging.kb_id,
                               message=f"Redis could not {operation}: {e}") from e

    @staticmethod
    def _fields(include_values: bool) -> list[str]:
        return [VCTR_PAYLOAD_KEY, VALUES_PAYLOAD_KEY] if include_values else [VCTR_PAYLOAD_KEY]

    @staticmethod
    def _name(point: VectorSearchResult) -> str:
        return (point.payload or {}).get(VCTR_PAYLOAD_KEY) or point.id

    def _stored(self, point: VectorSearchResult, include_values: bool) -> StoredVector:
        """A Qdrant point as a StoredVector.

        float64 is said only of values that hash to the vector's name. A point
        stored before KATO kept the exact values has none, and neither would a
        damaged one: both answer with Qdrant's own float32 numbers, named so.
        """
        name = self._name(point)
        if not include_values:
            return StoredVector(name=name)
        encoded = (point.payload or {}).get(VALUES_PAYLOAD_KEY)
        if encoded is not None:
            try:
                values = decode_values(encoded)
                if vector_name(values) == name:
                    return StoredVector(name=name, values=values.tolist(), precision='float64', normalized=False)
                logger.error(f"The exact values stored for {name} do not hash to its name; answering Qdrant's")
            except ValueError as e:
                logger.error(f"Unreadable exact values stored for {name}: {e}; answering Qdrant's")
        values = [] if point.vector is None else [float(v) for v in point.vector]
        return StoredVector(name=name, values=values, precision='float32', normalized=self.metric == 'cosine')
