"""
Vector Endpoints

Read-only views of the vectors a node has learned: one by name, a page of
them, their number, and the nearest to a given vector. None of them needs a
session, and none changes anything: no STM, no stored vector, no node setting.
"""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request

from kato.api.endpoints.sessions import _vector_dimension_error
from kato.api.schemas.vectors import (
    VectorCountResponse,
    VectorListResponse,
    VectorMatch,
    VectorRecord,
    VectorResponse,
    VectorSearchRequest,
    VectorSearchResponse,
)
from kato.exceptions import VectorDimensionError
from kato.searches.vector_reader import MAX_VECTORS_PER_RESPONSE, StoredVector, VectorReader

router = APIRouter(prefix="/vectors", tags=["vectors"])
logger = logging.getLogger('kato.api.vectors')

NODE_ID = Query(None, description="Node identifier (default: the X-Node-ID header's, else default_node)")


async def _reader(request: Request, node_id: str | None) -> tuple[VectorReader, str]:
    """The node's vector reader and the node's full id."""
    from kato.services.kato_fastapi import app_state, get_node_id_from_request

    if node_id is None:
        node_id = get_node_id_from_request(request)
    processor = await app_state.processor_manager.get_processor(node_id)
    vectors = processor.vector_processor
    return VectorReader(vectors.vector_indexer.engine, vectors.vector_staging), processor.id


def _record(vector: StoredVector) -> dict:
    return {
        "name": vector.name,
        "values": vector.values,
        "dimension": None if vector.values is None else len(vector.values),
        "precision": vector.precision,
        "normalized": vector.normalized,
    }


@router.get("", response_model=VectorListResponse)
async def list_vectors(
    request: Request,
    node_id: str | None = NODE_ID,
    limit: int = Query(100, ge=1, le=MAX_VECTORS_PER_RESPONSE, description="Vectors per page"),
    cursor: UUID | None = Query(None, description="next_cursor of the page before"),
    include_values: bool = Query(False, description="Return each vector's values"),
):
    """
    List the vectors this node has learned, a page at a time.

    The order is fixed by the vectors' names, whatever order they were learned
    in. A vector learned while a client is paging appears if it sorts after the
    cursor.
    """
    reader, node = await _reader(request, node_id)
    vectors, following = await reader.page(
        limit=limit, cursor=None if cursor is None else str(cursor), include_values=include_values)
    return VectorListResponse(vectors=[VectorRecord(**_record(v)) for v in vectors],
                              next_cursor=following, node_id=node)


# Before /{name}, which would otherwise take "count" for a vector's name.
@router.get("/count", response_model=VectorCountResponse)
async def count_vectors(request: Request, node_id: str | None = NODE_ID):
    """
    Count the vectors this node has learned.

    Exact, and node-wide: long-term memory is shared by every session of the
    node. A vector observed but not yet learned is not counted.
    """
    reader, node = await _reader(request, node_id)
    return VectorCountResponse(vector_count=await reader.count(), node_id=node)


@router.post("/search", response_model=VectorSearchResponse)
async def search_vectors(request: Request, search: VectorSearchRequest, node_id: str | None = NODE_ID):
    """
    Find the learned vectors nearest to a vector, without observing it.

    Bound the answer by number (`limit`), by distance (`max_distance`) or by
    both; at least one is required. The vector is not stored, enters no STM and
    does not set the node's dimension.
    """
    reader, node = await _reader(request, node_id)
    try:
        found = await reader.nearest(search.vector, limit=search.limit, max_distance=search.max_distance,
                                     exact=search.exact, include_values=search.include_values)
    except VectorDimensionError as e:
        raise _vector_dimension_error(e) from e
    return VectorSearchResponse(
        matches=[VectorMatch(rank=m.rank, score=m.score, distance=m.distance, **_record(m.vector))
                 for m in found.matches],
        metric=found.metric, exact=found.exact, truncated=found.truncated, node_id=node)


@router.get("/{name}", response_model=VectorResponse)
async def get_vector(
    request: Request,
    name: str = Path(..., description="Vector name: VCTR|<hash> (send the | as %7C), or the bare hash"),
    node_id: str | None = NODE_ID,
):
    """
    Get a vector's values by its name.

    Finds a vector the node has learned, or one observed in the node and still
    waiting for its learn.
    """
    reader, node = await _reader(request, node_id)
    vector = await reader.get(name)
    if vector is None:
        raise HTTPException(status_code=404, detail=f"Vector {name} not found")
    return VectorResponse(vector=VectorRecord(**_record(vector)), state=vector.state, node_id=node)
