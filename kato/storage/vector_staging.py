"""Observed vectors waiting for the learn that indexes them.

A vector reaches Qdrant only when a pattern that names it is learned, not when
it is observed: until then it must not turn up as a neighbour of other
observations. It has to wait somewhere between the observe and the learn, and
that place cannot be the processor. Every uvicorn worker has its own processor,
shared by all sessions on the node, so a vector held in memory reached Qdrant
only if the learn happened to land on the worker that took the observe -- and
then in whatever session learned next on that worker.

So it waits in Redis, which every worker sees. Keys are content-addressed,
``{kb_id}:vector_staging:{VCTR|hash}``, as vector names are hashes of their
data: two sessions observing the same vector stage the same key, and either one
learning it indexes it correctly. Keys live under the node's ``{kb_id}:``
prefix, so clear-all deletes them with the rest of the node's Redis keys.

Lifetime: a staged vector expires ``ttl`` seconds after it was last observed or
after the last observe in a session whose STM names it (see ``refresh``), so a
long training run keeps its early vectors. One that is never learned -- a
prediction-only client, or an STM that is cleared -- expires on its own.

The node's vector dimension is recorded here too, ``{kb_id}:vector_dimension``,
by the first vector observed on the node. Until the first learn creates the
node's Qdrant collection, this record is the only place that dimension is
kept, and it is what refuses a vector of another dimension at observe. It has
no TTL: the client chooses one dimension per node, and the first vector sent
says which. clear-all deletes it with the node's other keys.
"""

import base64
import io
import logging
from collections.abc import Iterable

import numpy as np

from kato.monitoring import recorder
from kato.representations.vector_object import VectorObject

logger = logging.getLogger('kato.storage.vector_staging')

VCTR_PREFIX = 'VCTR|'


def vector_names_in(stm: Iterable[Iterable[str]]) -> list[str]:
    """The distinct VCTR| symbols of an STM, in first-seen order."""
    return list(dict.fromkeys(
        symbol for event in stm for symbol in event
        if isinstance(symbol, str) and symbol.startswith(VCTR_PREFIX)
    ))


def _encode(vector) -> str:
    # .npy keeps dtype and shape exactly, so the decoded vector has the same
    # content-addressed name (VectorObject / vector_name). The Redis client
    # decodes responses as UTF-8, hence base64.
    buffer = io.BytesIO()
    np.save(buffer, np.asarray(vector), allow_pickle=False)
    return base64.b64encode(buffer.getvalue()).decode('ascii')


def _decode(raw) -> np.ndarray:
    if isinstance(raw, str):
        raw = raw.encode('ascii')
    return np.load(io.BytesIO(base64.b64decode(raw)), allow_pickle=False)


class VectorStaging:
    """Redis-backed staging for vectors observed but not yet learned."""

    def __init__(self, redis_client, kb_id: str):
        self.client = redis_client
        self.kb_id = kb_id

    def _key(self, name: str) -> str:
        return f"{self.kb_id}:vector_staging:{name}"

    def _dimension_key(self) -> str:
        return f"{self.kb_id}:vector_dimension"

    def node_dimension(self, dimension: int) -> int:
        """The node's vector dimension, recording `dimension` if it has none yet.

        The first vector observed on a node sets the dimension: SET NX writes it
        once, atomically, so of two first observations with different
        dimensions on different workers exactly one is recorded and the other
        reads it back. Nothing waits and nothing is released, so it is not a
        lock. Raises on a Redis failure: an observe must not go on without
        knowing the node's dimension.
        """
        key = self._dimension_key()
        # A second pass only when a clear-all deleted the record between the
        # lost SET NX and the read; a third is never expected.
        for _ in range(3):
            recorded = self.client.get(key)
            if recorded is not None:
                return int(recorded)
            if self.client.set(key, int(dimension), nx=True):
                return int(dimension)
        raise RuntimeError(f"Could not record the vector dimension of {self.kb_id}")

    def recorded_dimension(self) -> int | None:
        """The recorded dimension, or None. Never records one: for reads."""
        recorded = self.client.get(self._dimension_key())
        return None if recorded is None else int(recorded)

    def stage(self, vector_object: VectorObject, ttl_seconds: int) -> None:
        """Hold an observed vector until a learn indexes it. Raises on failure."""
        self.client.set(
            self._key(vector_object.name),
            _encode(vector_object.vector),
            ex=max(int(ttl_seconds), 1),
        )
        recorder.inc('cache', ('vector_staging', 'staged'))

    def refresh(self, names: list[str], ttl_seconds: int) -> None:
        """Extend the staged vectors among `names`; absent ones are skipped.

        Called on observe with the session's STM, so a vector observed early in
        a long sequence is still staged when that sequence is learned.
        """
        if not names:
            return
        pipe = self.client.pipeline(transaction=False)
        ttl = max(int(ttl_seconds), 1)
        for name in names:
            pipe.expire(self._key(name), ttl)
        pipe.execute()

    def fetch(self, names: list[str]) -> dict[str, VectorObject]:
        """Return the staged vectors among `names`, keyed by name."""
        if not names:
            return {}
        found: dict[str, VectorObject] = {}
        raw_values = self.client.mget([self._key(name) for name in names])
        for name, raw in zip(names, raw_values, strict=False):
            if raw is None:
                continue
            try:
                vector_object = VectorObject(_decode(raw))
            except Exception as e:
                logger.error(f"Unreadable staged vector {name}: {e}")
                continue
            if vector_object.name != name:
                # Indexing it under the wrong name would make the pattern's
                # symbol point at a different vector. Never expected: the
                # encoding round-trips dtype and shape exactly.
                logger.error(
                    f"Staged vector {name} decodes to {vector_object.name}; not indexing it"
                )
                continue
            found[name] = vector_object
        recorder.inc('cache', ('vector_staging', 'hit'), len(found))
        recorder.inc('cache', ('vector_staging', 'miss'), len(names) - len(found))
        return found

    def discard(self, names: list[str]) -> None:
        """Drop staged vectors once they are in Qdrant."""
        if names:
            self.client.delete(*[self._key(name) for name in names])
            recorder.inc('cache', ('vector_staging', 'discarded'), len(names))
