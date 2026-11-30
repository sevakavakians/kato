"""
Utility KATO Operation Endpoints

Utility endpoints for pattern management, configuration, and processor data access.

Note: All core KATO operations (observe, learn, predictions) must now use
session-based endpoints under /sessions/{session_id}/.
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Path, Query, Request

from kato.api.schemas.kato_ops import (
    DeprecatedCognitionDataResponse,
    DeprecatedPerceptDataResponse,
    PatternCountResponse,
    PatternResponse,
    SymbolAffinitiesResponse,
    SymbolAffinityResponse,
    SymbolStatsResponse,
)

router = APIRouter(tags=["kato-ops"])
logger = logging.getLogger('kato.api.kato_ops')


@router.get("/pattern/{pattern_id}", response_model=PatternResponse)
async def get_pattern(
    request: Request,
    pattern_id: str = Path(..., description="Pattern ID to retrieve"),
    node_id: Optional[str] = Query(None, description="Node identifier")
):
    """
    Get a specific pattern by ID.

    Args:
        pattern_id: Pattern identifier (PTRN|<hash>)
        node_id: Node identifier (defaults to header-based node_id)

    Returns:
        Pattern data and node_id
    """
    from kato.services.kato_fastapi import app_state, get_node_id_from_request

    # Use header-based node ID if not provided
    if node_id is None:
        node_id = get_node_id_from_request(request)

    processor = await app_state.processor_manager.get_processor(node_id)

    try:
        pattern = processor.get_pattern(pattern_id)
        # get_pattern answers "not found" with a non-empty dict whose status is
        # 'error', so testing for emptiness alone never reached the 404.
        if not pattern or pattern.get('status') != 'okay':
            raise HTTPException(status_code=404, detail=f"Pattern {pattern_id} not found")

        return {"pattern": pattern, "node_id": processor.id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting pattern {pattern_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Pattern retrieval failed: {str(e)}")


@router.get("/patterns/count", response_model=PatternCountResponse)
async def get_pattern_count(
    request: Request,
    node_id: Optional[str] = Query(None, description="Node identifier"),
    flush: bool = Query(True, description="Drain pending writes for read-your-writes accuracy")
):
    """
    Get the number of patterns learned in this node's long-term memory.

    Patterns are scoped to node_id (long-term memory is shared by all sessions
    on the same node), so this count is node-wide, not session-specific.

    Args:
        node_id: Node identifier (defaults to header-based node_id)
        flush: Flush pending writes before counting. Patterns are written with
            wait_for_async_insert=0, so a count taken immediately after learn()
            can miss rows unless the async insert queue is drained first.
            Set false for frequent polling where a ~200ms lag is acceptable.

    Returns:
        Pattern count and node_id
    """
    from kato.services.kato_fastapi import app_state, get_node_id_from_request

    if node_id is None:
        node_id = get_node_id_from_request(request)

    processor = await app_state.processor_manager.get_processor(node_id)

    try:
        # Called directly, not through asyncio.to_thread. The thread was there
        # because flush_async_insert_queue() used to sleep 0.5s when it lacked the
        # FLUSH privilege; it no longer sleeps -- it latches the refusal and
        # returns -- so the reason is gone and the thread was actively harmful.
        # clickhouse-connect clients are session-bound, and this shares one with
        # every other caller, so querying it off the event loop could collide with
        # a concurrent request and raise "Attempt to execute concurrent queries
        # within the same session", surfacing as a 500 on that other request.
        # Every other ClickHouse read in the service runs on this thread, which is
        # what serialises them.
        count = processor.get_pattern_count(flush)
        return {"pattern_count": count, "node_id": processor.id}
    except Exception as e:
        logger.error(f"Error getting pattern count: {e}")
        raise HTTPException(status_code=500, detail=f"Pattern count retrieval failed: {str(e)}")


@router.get("/percept-data", deprecated=True, response_model=DeprecatedPerceptDataResponse)
async def get_percept_data(
    request: Request,
    node_id: Optional[str] = Query(None, description="Node identifier")
):
    """
    DEPRECATED: Get current percept data from processor.

    This endpoint is deprecated in v3.0+ stateless architecture.
    Use session-based endpoint: GET /sessions/{session_id}/percept-data instead.

    Args:
        node_id: Node identifier (defaults to header-based node_id)

    Returns:
        Empty percept data and deprecation warning
    """
    from kato.services.kato_fastapi import app_state, get_node_id_from_request

    # Use header-based node ID if not provided
    if node_id is None:
        node_id = get_node_id_from_request(request)

    processor = await app_state.processor_manager.get_processor(node_id)

    return {
        "percept_data": {},
        "node_id": processor.id,
        "warning": "Use /sessions/{session_id}/percept-data for session-aware data."
    }


@router.get("/cognition-data", deprecated=True, response_model=DeprecatedCognitionDataResponse)
async def get_cognition_data(
    request: Request,
    node_id: Optional[str] = Query(None, description="Node identifier")
):
    """
    DEPRECATED: Get current cognition data from processor.

    This endpoint is deprecated in v3.0+ stateless architecture.
    Use session-based endpoint: GET /sessions/{session_id}/cognition-data instead.

    Args:
        node_id: Node identifier (defaults to header-based node_id)

    Returns:
        Empty cognition data and deprecation warning
    """
    from kato.services.kato_fastapi import app_state, get_node_id_from_request

    # Use header-based node ID if not provided
    if node_id is None:
        node_id = get_node_id_from_request(request)

    processor = await app_state.processor_manager.get_processor(node_id)

    return {
        "cognition_data": {
            "predictions": [],
            "emotives": {},
            "symbols": [],
            "command": "",
            "metadata": {},
            "path": [],
            "strings": [],
            "vectors": [],
            "short_term_memory": []
        },
        "node_id": processor.id,
        "warning": "Use /sessions/{session_id}/cognition-data for session-aware data."
    }


@router.get("/symbols/affinity", response_model=SymbolAffinitiesResponse)
async def get_all_symbol_affinities(
    request: Request,
    node_id: Optional[str] = Query(None, description="Node identifier")
):
    """
    Get cumulative emotive affinity for all symbols in this node's knowledge base.

    Affinity is a running sum of averaged emotive values accumulated each time
    a pattern containing the symbol is learned with emotives.

    Args:
        node_id: Node identifier (defaults to header-based node_id)

    Returns:
        Dictionary of symbol affinities and node_id
    """
    from kato.services.kato_fastapi import app_state, get_node_id_from_request

    if node_id is None:
        node_id = get_node_id_from_request(request)

    processor = await app_state.processor_manager.get_processor(node_id)

    try:
        affinities = processor.pattern_processor.superkb.redis_writer.get_all_symbol_affinities()
        return {"affinities": affinities, "node_id": processor.id}
    except Exception as e:
        logger.error(f"Error getting symbol affinities: {e}")
        raise HTTPException(status_code=500, detail=f"Symbol affinity retrieval failed: {str(e)}")


@router.get("/symbols/stats", response_model=SymbolStatsResponse)
async def get_all_symbol_stats(
    request: Request,
    node_id: Optional[str] = Query(None, description="Node identifier")
):
    """
    Get frequency and pattern member frequency (PMF) for all symbols in this node's knowledge base.

    Args:
        node_id: Node identifier (defaults to header-based node_id)

    Returns:
        Dictionary of symbol stats and node_id
    """
    from kato.services.kato_fastapi import app_state, get_node_id_from_request

    if node_id is None:
        node_id = get_node_id_from_request(request)

    processor = await app_state.processor_manager.get_processor(node_id)

    try:
        symbols = processor.pattern_processor.superkb.redis_writer.get_all_symbols_batch()
        return {"symbols": symbols, "node_id": processor.id}
    except Exception as e:
        logger.error(f"Error getting symbol stats: {e}")
        raise HTTPException(status_code=500, detail=f"Symbol stats retrieval failed: {str(e)}")


@router.get("/symbols/{symbol}/affinity", response_model=SymbolAffinityResponse)
async def get_symbol_affinity(
    request: Request,
    symbol: str = Path(..., description="Symbol name"),
    node_id: Optional[str] = Query(None, description="Node identifier")
):
    """
    Get cumulative emotive affinity for a specific symbol.

    Args:
        symbol: Symbol name
        node_id: Node identifier (defaults to header-based node_id)

    Returns:
        Symbol affinity data and node_id
    """
    from kato.services.kato_fastapi import app_state, get_node_id_from_request

    if node_id is None:
        node_id = get_node_id_from_request(request)

    processor = await app_state.processor_manager.get_processor(node_id)

    try:
        affinity = processor.pattern_processor.superkb.redis_writer.get_symbol_affinity(symbol)
        return {"symbol": symbol, "affinity": affinity, "node_id": processor.id}
    except Exception as e:
        logger.error(f"Error getting affinity for symbol {symbol}: {e}")
        raise HTTPException(status_code=500, detail=f"Symbol affinity retrieval failed: {str(e)}")
