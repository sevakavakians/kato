"""
Session Management Endpoints

Handles session creation, management, and session-scoped KATO operations.
"""

import asyncio
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from kato.api.schemas import (
    CreateSessionRequest,
    FinalizeTrainingResult,
    LearnResult,
    NodeConfigRequest,
    NodeConfigResponse,
    ObservationData,
    ObservationResult,
    ObservationSequenceRequest,
    ObservationSequenceResult,
    PatternBatchRequest,
    PredictionsResponse,
    PurgePatternsRequest,
    PurgePatternsResponse,
    RetirePatternsResponse,
    SessionResponse,
    STMResponse,
    UnRetirePatternsResponse,
)
from kato.api.schemas.session_extra import (
    AllClearedResponse,
    CognitionDataResponse,
    PerceptDataResponse,
    SessionConfigResponse,
    SessionConfigUpdateResponse,
    SessionCountResponse,
    SessionDeletedResponse,
    SessionExistsResponse,
    SessionExtendResponse,
    STMClearedResponse,
)
from kato.config.session_config import NODE_DEFAULT_PERSISTENCE, SessionConfiguration
from kato.config.settings import SESSION_TTL_MAX
from kato.exceptions import (
    DataConsistencyError,
    RetiredPatternError,
    StorageError,
    VectorDimensionError,
)
from kato.monitoring import recorder

router = APIRouter(prefix="/sessions", tags=["sessions"])
logger = logging.getLogger('kato.api.sessions')


async def _commit_session(
    session,
    *,
    operation: str,
    persisted: dict[str, Any] | None = None,
    safe_recovery: list[str] | None = None,
    context: dict[str, Any] | None = None,
) -> None:
    """Save a session, or fail with the error that tells the client what happened.

    - Saved: returns.
    - The session expired or was deleted during the request: 404, naming
      anything durable the request already did.
    - Redis would not take the write and nothing durable happened (or the
      operation is safe to repeat): StorageError, a 503 the client may retry.
    - Redis would not take the write after something durable happened (a
      pattern was learned): DataConsistencyError, a 500 that is not retryable,
      listing what took effect -- a blind re-send would learn it twice.
    """
    from kato.services.kato_fastapi import app_state

    try:
        saved = await app_state.session_manager.update_session(session)
    except StorageError as e:
        if persisted:
            raise DataConsistencyError(
                resource_id=session.session_id,
                consistency_type="session_not_saved_after_durable_write",
                message=(f"{operation}: the changes in context.persisted were made, "
                         "but the session's new state could not be saved"),
                context={
                    "operation": operation,
                    "persisted": persisted,
                    "not_persisted": "the session's STM, accumulators and predictions",
                    "safe_recovery": safe_recovery or [],
                    "cause": e.message,
                    **(context or {}),
                },
            ) from e
        e.context.update({"operation": operation, **(context or {})})
        raise
    if not saved:
        detail: dict[str, Any] = {
            "code": "SESSION_NOT_FOUND",
            "message": f"Session {session.session_id} expired or was deleted during the request",
            "session_id": session.session_id,
        }
        if persisted:
            detail["persisted"] = persisted
        raise HTTPException(404, detail=detail)


async def _publish_sequence_events(processor, session, events: list[tuple]) -> None:
    """Log an observe-sequence's STM operations, in order, after its save."""
    stm_mode = getattr(session.session_config, 'stm_mode', None)
    for kind, first, second in events:
        if kind == "observe":
            await processor.publish_observed(first, second, session_id=session.session_id,
                                             stm_mode=stm_mode)
        else:
            await processor.publish_learned(session_id=session.session_id, pattern_name=first,
                                            events_learned=second)


def _stm_digest(session) -> str:
    """Fingerprint of what a learn consumes: the STM and its accumulators."""
    import hashlib
    import json

    material = json.dumps(
        [session.stm, session.emotives_accumulator, session.metadata_accumulator],
        sort_keys=True, default=str,
    )
    return hashlib.sha1(material.encode(), usedforsecurity=False).hexdigest()


def _observation(data, unique_id: str, source: str) -> dict[str, Any]:
    """The observation processor.observe takes, from one request item."""
    return {
        'strings': data.strings,
        'vectors': data.vectors,
        'emotives': data.emotives,
        'metadata': data.metadata,
        'unique_id': unique_id,
        'source': source,
    }


def _vector_dimension_error(e: VectorDimensionError, **position: Any) -> HTTPException:
    """The 400 for a vector of the wrong dimension. ``position`` places it in a batch."""
    return HTTPException(
        status_code=400,
        detail={
            "error": "VectorDimensionError",
            "message": str(e),
            **position,
            "expected_dimension": e.context.get('expected_dimension'),
            "actual_dimension": e.context.get('actual_dimension'),
            "vector_name": e.context.get('vector_name'),
        },
    )

# Per-process TTL cache for /sessions/count. Dashboard polls this every few
# seconds; the underlying Redis lookup is cheap with the active-sessions
# index, but back-to-back polls collapse here for free.
_SESSION_COUNT_CACHE_TTL = float(os.getenv('SESSION_COUNT_CACHE_TTL_SECONDS', '5'))
_session_count_cache: dict = {"value": None, "expires_at": 0.0}



async def _with_node_persistence(effective_config: dict, session) -> dict:
    """The session's effective config, with `persistence` filled from its node.

    A session that has not set its own `persistence` reads its node's maximum
    (the node's own value, or 5), so that is the value it reports.
    """
    if effective_config.get('persistence') is None:
        from kato.services.kato_fastapi import app_state

        processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)
        superkb = processor.pattern_processor.superkb
        effective_config['persistence'] = await asyncio.to_thread(superkb.node_max_persistence)
    return effective_config

@router.post("", response_model=SessionResponse)
async def create_session(request: CreateSessionRequest):
    """
    Create a new isolated session for a user.

    This enables multiple users to use KATO simultaneously
    without any data collision.
    """
    logger.debug(f"create_session endpoint called with node_id: {request.node_id}")
    from kato.config.configuration_service import get_configuration_service
    from kato.services.kato_fastapi import app_state

    # Validate create-time config through the same validator the config-update
    # endpoint uses. Without this, an invalid value here would be swallowed by
    # SessionConfiguration.update() and silently fall back to the default.
    config_service = get_configuration_service()
    session_config = request.config
    if session_config:
        validation_errors = config_service.validate_configuration_update(session_config)
        if validation_errors:
            logger.error(f"Session config validation failed: {validation_errors}")
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "Configuration validation failed",
                    "validation_errors": validation_errors
                }
            )

        # Same normalization the config-update endpoint applies. Without it,
        # creating a session with use_token_matching=false left sort_symbols
        # true, so the two endpoints disagreed about an identical request body.
        session_config = config_service.normalize_session_config(session_config)

    logger.debug(f"Creating session with manager id: {id(app_state.session_manager)}")
    logger.debug(f"Calling session_manager.create_session for node: {request.node_id}")
    session = await app_state.session_manager.create_session(
        node_id=request.node_id,
        config=session_config,
        metadata=request.metadata,
        ttl_seconds=request.ttl_seconds
    )
    logger.debug(f"Session created: {session.session_id}")
    recorder.inc('sessions', ('created',))

    # Get effective config (merges session config with system defaults)
    defaults = config_service.get_default_configuration()
    effective_config = session.session_config.get_effective_config(defaults) if hasattr(session, 'session_config') else {}
    effective_config = await _with_node_persistence(effective_config, session)

    return SessionResponse(
        session_id=session.session_id,
        node_id=session.node_id,
        created_at=session.created_at,
        expires_at=session.expires_at,
        ttl_seconds=session.ttl_seconds,
        metadata=session.metadata,
        session_config=effective_config,
        ignored_config_keys=SessionConfiguration.ignored_keys(request.config or {}),
    )


@router.get("/count", response_model=SessionCountResponse)
async def get_active_session_count():
    """Get the count of active sessions"""
    from kato.services.kato_fastapi import app_state

    now = time.time()
    cached = _session_count_cache["value"]
    if cached is not None and now < _session_count_cache["expires_at"]:
        recorder.inc('cache', ('session_count', 'hit'))
        return {"active_session_count": cached}

    recorder.inc('cache', ('session_count', 'miss'))
    logger.debug("Getting active session count")
    try:
        count = await app_state.session_manager.get_active_session_count_async()
        _session_count_cache["value"] = count
        _session_count_cache["expires_at"] = now + _SESSION_COUNT_CACHE_TTL
        return {"active_session_count": count}
    except Exception as e:
        logger.error(f"Error getting session count: {e}")
        raise HTTPException(status_code=500, detail="Failed to get session count")


@router.get("/{session_id}/exists", response_model=SessionExistsResponse)
async def check_session_exists(session_id: str):
    """
    Check if session exists without extending its TTL.

    This endpoint is useful for testing expiration behavior since
    it won't trigger auto-extension when SESSION_AUTO_EXTEND is enabled.

    Returns:
        exists: Whether session exists in Redis
        expired: Whether session has expired (if exists)
    """
    from kato.services.kato_fastapi import app_state

    # Check Redis directly first to avoid auto-deletion of expired sessions
    if hasattr(app_state.session_manager, 'redis_client'):
        if not app_state.session_manager._connected:
            await app_state.session_manager.initialize()

        manager = app_state.session_manager
        key = f"{manager.key_prefix}{session_id}"
        # A session key exists until its TTL runs out, so existing means live.
        # Nothing here deletes or extends anything.
        if await manager.redis_client.exists(key):
            return {"exists": True, "expired": False, "session_id": session_id}

        # Gone. A session that is still in the active-sessions index was
        # created and never explicitly deleted, so its TTL ran out. Tidy the
        # index entry while here.
        expired = bool(await manager.redis_client.sismember(manager.active_sessions_key, session_id))
        if expired:
            await manager.redis_client.srem(manager.active_sessions_key, session_id)
        return {"exists": False, "expired": expired, "session_id": session_id}

    # Fallback for non-Redis session manager
    session = await app_state.session_manager.get_session(session_id, check_only=True)
    return {
        "exists": session is not None,
        "expired": False if session else False,
        "session_id": session_id
    }


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session_info(session_id: str):
    """Get information about a session"""
    from kato.config.configuration_service import get_configuration_service
    from kato.services.kato_fastapi import app_state

    logger.debug(f"Getting session info for: {session_id}")
    session = await app_state.session_manager.get_session(session_id)

    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    # Calculate TTL from expires_at - current time
    ttl_seconds = int((session.expires_at - datetime.now(timezone.utc)).total_seconds())

    # Get effective config (merges session config with system defaults)
    config_service = get_configuration_service()
    defaults = config_service.get_default_configuration()
    effective_config = session.session_config.get_effective_config(defaults) if hasattr(session, 'session_config') else {}
    effective_config = await _with_node_persistence(effective_config, session)

    return SessionResponse(
        session_id=session.session_id,
        node_id=session.node_id,
        created_at=session.created_at,
        expires_at=session.expires_at,
        ttl_seconds=max(0, ttl_seconds),  # Ensure non-negative
        metadata=session.metadata,
        session_config=effective_config
    )


@router.delete("/{session_id}", response_model=SessionDeletedResponse)
async def delete_session(session_id: str):
    """Delete a session and cleanup resources"""
    from kato.services.kato_fastapi import app_state

    deleted = await app_state.session_manager.delete_session(session_id)

    if not deleted:
        raise HTTPException(404, detail=f"Session {session_id} not found")

    recorder.inc('sessions', ('deleted',))
    return {"status": "deleted", "session_id": session_id}


@router.get("/{session_id}/config", response_model=SessionConfigResponse)
async def get_session_config(session_id: str):
    """
    Get effective configuration for a session.

    Returns all configurable parameters with their effective values
    (session overrides or system defaults).
    """
    from kato.config.configuration_service import get_configuration_service
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)

    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    # Get configuration service
    config_service = get_configuration_service()

    # Get defaults
    defaults = config_service.get_default_configuration()

    # Get effective config (merges session config with defaults)
    effective_config = session.session_config.get_effective_config(defaults)
    effective_config = await _with_node_persistence(effective_config, session)

    return {
        "session_id": session_id,
        "config": effective_config
    }


@router.post("/{session_id}/config", response_model=SessionConfigUpdateResponse)
async def update_session_config(session_id: str, request_data: dict[str, Any]):
    """Update session configuration parameters"""
    from kato.config.configuration_service import get_configuration_service
    from kato.services.kato_fastapi import app_state

    logger.debug("Updating config for session %s with data: %s", session_id, request_data)

    session = await app_state.session_manager.get_session(session_id)

    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found")

    # Extract config from request - it comes as {"config": {...}}
    config = request_data.get('config', request_data)
    logger.debug(f"Extracted config: {config}")
    # Keys that are not configuration fields are never applied; say which.
    ignored_keys = SessionConfiguration.ignored_keys(config) if isinstance(config, dict) else []

    # Validate configuration using ConfigurationService
    config_service = get_configuration_service()
    validation_errors = config_service.validate_configuration_update(config)

    if validation_errors:
        logger.error(f"Configuration validation failed: {validation_errors}")
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Configuration validation failed",
                "validation_errors": validation_errors
            }
        )

    # Derive sort_symbols from use_token_matching where only one was supplied,
    # and warn on a conflicting pair. Shared with the create endpoint so an
    # identical request body produces identical configuration either way. The
    # mismatch check runs against the session's effective config, so setting
    # sort_symbols alone against an opposing stored value is caught too.
    config = config_service.normalize_session_config(
        config,
        current=session.session_config.get_effective_config(
            config_service.get_default_configuration()
        ),
    )

    # Update through SessionConfiguration.update(), which validates every field
    # and rolls back atomically on failure. The previous setattr loop bypassed
    # validate() entirely, so out-of-range filter parameters (jaccard_threshold,
    # length ratios, minhash bands...) reached the query layer unchecked, and
    # identity fields like node_id could be overwritten. validate_configuration_update()
    # above only covers a subset of the settings.
    if not session.session_config.update(config):
        # The request's own values passed above, so a value already stored on
        # the session is what fails; name it like every other refusal.
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Configuration validation failed",
                "validation_errors": session.session_config.validation_errors()
                or {"config": "The configuration could not be applied"},
            },
        )

    # Save the updated session to Redis. Nothing durable happened yet, so a
    # failure is a retryable 503.
    logger.debug("Saving updated session to Redis")
    await _commit_session(session, operation="update_config")
    logger.debug(f"Session saved successfully with config: {session.session_config.get_config_only()}")

    # Note: Processors are stateless and receive config as parameters.
    # The updated config will be used on the next observe/prediction call.
    # No need to update existing processor instances.

    return {"status": "okay", "message": "Configuration updated", "session_id": session_id,
            "ignored_keys": ignored_keys}


@router.post("/{session_id}/extend", response_model=SessionExtendResponse)
async def extend_session(
    session_id: str,
    ttl_seconds: int = Query(3600, ge=1, le=SESSION_TTL_MAX,
                             description="New TTL in seconds, counted from now"),
):
    """Give a session a new TTL, counted from now.

    The new TTL also becomes the session's sliding window for later accesses.
    """
    from kato.services.kato_fastapi import app_state

    extended = await app_state.session_manager.extend_session(session_id, ttl_seconds)

    if not extended:
        raise HTTPException(404, detail=f"Session {session_id} not found")

    return {"status": "extended", "session_id": session_id, "ttl_seconds": ttl_seconds}


@router.post("/{session_id}/observe", response_model=ObservationResult)
async def observe_in_session(
    session_id: str,
    data: ObservationData,
    request: Request
):
    """
    Process an observation in a specific session context.

    This is the core endpoint that enables multi-user support.
    Each session maintains its own isolated STM.
    """
    logger.debug(f"observe_in_session called for session: {session_id}")
    from kato.services.kato_fastapi import app_state

    # Get session lock first to ensure proper serialization
    logger.debug(f"Getting session lock for: {session_id}")
    lock = await app_state.session_manager.get_session_lock(session_id)
    logger.debug(f"Got lock result: {lock is not None} for {session_id}")
    if not lock:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    async with lock:
        # Get fresh session state inside the lock to avoid race conditions
        session = await app_state.session_manager.get_session(session_id)
        if not session:
            raise HTTPException(404, detail=f"Session {session_id} not found or expired")

        # Get node's processor (isolated per node) with session configuration
        logger.debug(f"Observe: session node_id: {session.node_id}, session_id: {session_id}")
        logger.debug(f"Getting processor for node {session.node_id} with session config: {session.session_config.get_config_only()}")
        processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)
        logger.debug(f"Observe: got processor with ID: {processor.id}")

        # Process observation - NO PROCESSOR LOCK NEEDED (stateless processor)
        # Processor accepts session state as parameter and returns new state
        observation = _observation(data, f"obs-{uuid.uuid4().hex}", 'session')

        try:
            # Call stateless observe() - pass session state, get new state back
            result = await processor.observe(
                observation,
                session_state=session,
                config=session.session_config
            )
        except VectorDimensionError as e:
            logger.error(f"Vector dimension error in session {session_id}: {e}")
            raise _vector_dimension_error(e) from e

        # Update session with new state returned by processor
        session.apply_observe_result(result)

        # Save updated session (outside processor lock but inside session lock).
        # If auto-learn fired, a pattern is already learned; a failed save must
        # say so instead of inviting a re-send that would learn it again.
        logger.debug(f"Saving session with STM: {session.stm}")
        auto_learned = result.get('auto_learned_pattern')
        await _commit_session(
            session,
            operation="observe",
            persisted={"auto_learned_pattern": auto_learned} if auto_learned else None,
            safe_recovery=[
                "The session still holds the STM from before this observation",
                "POST /sessions/{id}/clear-stm, then continue with the next observation",
            ] if auto_learned else None,
        )
        # Saved: record it in the node's distributed STM log.
        await processor.publish_observed(observation, result, session_id=session_id,
                                         stm_mode=getattr(session.session_config, 'stm_mode', None))

    return ObservationResult(
        status="okay",
        session_id=session_id,
        processor_id=session.node_id,  # For v1 compatibility
        stm_length=len(session.stm),
        time=session.time,
        unique_id=result.get('unique_id', ''),
        auto_learned_pattern=result.get('auto_learned_pattern'),
        auto_learn_refused_pattern=result.get('auto_learn_refused_pattern'),
        vector_search=result.get('vector_search'),
    )


@router.get("/{session_id}/stm", response_model=STMResponse)
async def get_session_stm(session_id: str):
    """Get the short-term memory for a specific session"""
    from kato.services.kato_fastapi import app_state

    logger.debug(f"Getting STM for session: {session_id}")

    session = await app_state.session_manager.get_session(session_id)

    if not session:
        logger.warning(f"Session {session_id} not found")
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    # NOTE: With stateless processors, session is the source of truth
    # No need to sync from processor (processor doesn't hold state)

    logger.debug(f"Successfully retrieved session {session_id}")
    return STMResponse(
        stm=session.stm,
        session_id=session_id,
        length=len(session.stm)
    )


@router.post("/{session_id}/learn", response_model=LearnResult)
async def learn_in_session(session_id: str):
    """Learn a pattern from the session's current STM.

    Safe to retry. Before the session is saved, the learn is recorded in a
    receipt (the session's revision and a digest of the STM it consumed). If
    the save then fails, the client gets a 503 and the STM is unchanged; the
    retry finds the receipt, does not learn the pattern a second time, and
    finishes the save (`replayed: true`).
    """
    from kato.services.kato_fastapi import app_state

    manager = app_state.session_manager
    lock = await manager.get_session_lock(session_id)
    if not lock:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    async with lock:
        # Read inside the lock, so the STM learned is the STM saved over.
        session = await manager.get_session(session_id)
        if not session:
            raise HTTPException(404, detail=f"Session {session_id} not found or expired")
        if not session.stm:
            raise HTTPException(400, detail="Cannot learn from empty STM")

        processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)

        # Count the events learned before the STM is emptied.
        learned_event_count = len(session.stm)
        digest = _stm_digest(session)
        receipt = await manager.get_learn_receipt(session_id)
        replayed = bool(
            receipt
            and receipt.get("revision") == session.revision
            and receipt.get("stm_digest") == digest
        )
        if replayed:
            # A previous attempt learned this exact STM and could not save the
            # session afterwards. Do not learn it again; finish the save.
            pattern_name = receipt["pattern_name"]
            receipt_written = True
            logger.info(f"Learn retry for {session_id}: {pattern_name} was already learned")
        else:
            # NO PROCESSOR LOCK NEEDED (stateless processor)
            pattern_name = await processor.learn(session_state=session, config=session.session_config)
            receipt_written = await manager.put_learn_receipt(
                session_id,
                {"revision": session.revision, "stm_digest": digest,
                 "pattern_name": pattern_name, "events": learned_event_count},
                session.ttl_seconds,
            )

        # Update session state: empties the STM and resets the accumulators
        session.apply_learn_result()

        try:
            await _commit_session(
                session,
                operation="learn",
                persisted=None if receipt_written else {"pattern_name": pattern_name},
                safe_recovery=[
                    "The pattern is learned but the session still holds the STM it was learned from",
                    "POST /sessions/{id}/clear-stm before observing again",
                ],
            )
        except StorageError as e:
            # The receipt makes a retry safe: it will not learn the pattern again.
            e.context.update({"pattern_name": pattern_name, "learned": True, "replay_safe": True})
            raise
        # Saved: record it in the node's distributed STM log.
        await processor.publish_learned(session_id=session_id, pattern_name=pattern_name,
                                        events_learned=learned_event_count)

    return LearnResult(
        status="learned",
        pattern_name=pattern_name,
        session_id=session_id,
        message=f"Learned pattern {pattern_name} from {learned_event_count} events",
        replayed=replayed,
    )


@router.post("/{session_id}/finalize-training", response_model=FinalizeTrainingResult)
async def finalize_training(session_id: str):
    """
    Run post-training computations for all patterns in this session's node.

    Computes and stores Shannon entropy and TF (term frequency) vectors for
    every pattern in the node's knowledge base. These metrics are pattern-intrinsic
    but depend on corpus-level statistics that are only stable after training.

    Call this once after a training session is complete, before running predictions.
    """
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    processor = await app_state.processor_manager.get_processor(
        session.node_id, session.session_config
    )

    result = await processor.finalize_training()

    return FinalizeTrainingResult(
        status=result['status'],
        patterns_processed=result['patterns_processed'],
        time_ms=result['time_ms'],
        session_id=session_id,
        node_id=session.node_id,
        message=f"Computed Shannon entropy and TF vectors for {result['patterns_processed']} patterns in {result['time_ms']}ms"
    )


@router.post(
    "/{session_id}/patterns/retire",
    response_model=RetirePatternsResponse,
)
async def retire_session_patterns(session_id: str, data: PatternBatchRequest):
    """Hide patterns from this session's node without deleting them.

    Retirement is a tombstone: the learned rows stay, and every prediction path
    filters them out. GET /pattern/{id} still returns them, marked retired, so a
    pattern can be inspected before a purge. It is node-scoped, so it affects every session sharing the node_id,
    and it is durable -- it outlives the session that issued it, as learned
    patterns do.

    Idempotent. The response separates ids newly retired from ids already retired.
    Reversible via un-retire.
    """
    from kato.services.kato_fastapi import app_state

    # Take the lock first and 404 on a missing one, as observe does: get_session_lock
    # returns None for a session that does not exist, and `async with None` would
    # surface as a 500 rather than the 404 the caller should see.
    lock = await app_state.session_manager.get_session_lock(session_id)
    if not lock:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    async with lock:
        session = await app_state.session_manager.get_session(session_id)
        if not session:
            raise HTTPException(404, detail=f"Session {session_id} not found or expired")

        processor = await app_state.processor_manager.get_processor(
            session.node_id, session.session_config
        )
        result = processor.pattern_processor.retire_patterns(data.pattern_ids)

        # The session may be holding a prediction snapshot that names something
        # just retired; re-filter it rather than serve a stale list.
        session.predictions = processor.pattern_processor.filter_retired_predictions(
            session.predictions
        )
        # Retirement is idempotent, so a failed save is a retryable 503; the
        # result travels in the error so it is not lost.
        await _commit_session(session, operation="retire_patterns",
                              context={"retire_result": result})

    return RetirePatternsResponse(
        status="okay",
        session_id=session_id,
        node_id=session.node_id,
        requested=len(data.pattern_ids),
        **result,
    )


async def _node_config_response(session_id: str, session, processor) -> NodeConfigResponse:
    superkb = processor.pattern_processor.superkb
    own = await asyncio.to_thread(superkb.clickhouse_writer.get_node_max_persistence)
    return NodeConfigResponse(
        status="okay",
        session_id=session_id,
        node_id=session.node_id,
        max_persistence=NODE_DEFAULT_PERSISTENCE if own is None else own,
        source="default" if own is None else "node",
    )


@router.get("/{session_id}/node-config", response_model=NodeConfigResponse)
async def get_node_config(session_id: str):
    """The maximum emotives window of this session's node.

    `source` is "node" when the node set its own maximum and "default" when it
    uses the default, 5.
    """
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")
    processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)
    return await _node_config_response(session_id, session, processor)


@router.post("/{session_id}/node-config", response_model=NodeConfigResponse)
async def set_node_config(session_id: str, data: NodeConfigRequest):
    """Set the maximum emotives window of this session's node.

    Node-scoped, like retirement: it applies to every session sharing the
    node_id, and it outlives the session that set it. It can be raised or
    lowered at any time, with no need to clear the node:

    - reads follow it at once: predictions average the newest
      min(session persistence, node maximum) entries;
    - each later learn of a pattern trims that pattern's stored window to it;
    - stored windows are not rewritten when it changes, so after a lower and a
      raise, a pattern not learned in between still holds its older entries.

    `max_persistence: null` removes the node's own value (back to the default,
    5). clear-all keeps it: the maximum is the node's configuration, not its
    memory.
    """
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")
    processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)
    clickhouse_writer = processor.pattern_processor.superkb.clickhouse_writer
    await asyncio.to_thread(clickhouse_writer.set_node_max_persistence, data.max_persistence)
    return await _node_config_response(session_id, session, processor)


@router.post(
    "/{session_id}/patterns/un-retire",
    response_model=UnRetirePatternsResponse,
)
async def un_retire_session_patterns(session_id: str, data: PatternBatchRequest):
    """Remove tombstones, making the patterns visible and learnable again.

    Without this, retirement would be irreversible and a mistaken call would
    permanently prevent that sequence from being learned on the node, since
    learnPattern refuses a tombstoned hash.

    The response separates ids whose tombstone was removed from ids that were not
    retired in the first place.
    """
    from kato.services.kato_fastapi import app_state

    lock = await app_state.session_manager.get_session_lock(session_id)
    if not lock:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    async with lock:
        session = await app_state.session_manager.get_session(session_id)
        if not session:
            raise HTTPException(404, detail=f"Session {session_id} not found or expired")

        processor = await app_state.processor_manager.get_processor(
            session.node_id, session.session_config
        )
        result = processor.pattern_processor.un_retire_patterns(data.pattern_ids)

    return UnRetirePatternsResponse(
        status="okay",
        session_id=session_id,
        node_id=session.node_id,
        requested=len(data.pattern_ids),
        **result,
    )


@router.post(
    "/{session_id}/patterns/purge",
    response_model=PurgePatternsResponse,
)
async def purge_session_patterns(session_id: str, data: PurgePatternsRequest):
    """Permanently erase retired patterns and reverse their contribution.

    Only retired patterns can be purged, so erasure always goes through a
    reversible step first: retire, confirm the effect on predictions, then purge.
    Node-scoped and irreversible -- unlike retirement, there is no undo.

    Each pattern's rows are deleted from both stores and its share of the node's
    symbol, affinity and global counters is subtracted, leaving the node as if it
    had never been learned. The tombstone itself is kept, so the same sequence is
    not silently re-learned afterwards; un-retire it first if it should exist
    again.

    Resumable: a purge interrupted part way through reports what failed and why,
    and re-issuing the call continues it. Returns 'partial' when some ids failed,
    with a reason per id.

    Precomputed entropy metrics for the node are invalidated, because they are
    derived from node-wide statistics this changes. Predictions stay correct --
    they fall back to computing the metrics per request -- but re-running
    finalize-training restores the precomputation.
    """
    from kato.services.kato_fastapi import app_state

    lock = await app_state.session_manager.get_session_lock(session_id)
    if not lock:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    async with lock:
        session = await app_state.session_manager.get_session(session_id)
        if not session:
            raise HTTPException(404, detail=f"Session {session_id} not found or expired")

        processor = await app_state.processor_manager.get_processor(
            session.node_id, session.session_config
        )
        result = await processor.pattern_processor.purge_retired_patterns(
            pattern_names=data.pattern_ids,
            max_patterns=data.max_patterns,
            vector_indexer=processor.vector_processor.vector_indexer,
        )

        # A stored prediction snapshot may name a pattern that no longer exists.
        session.predictions = processor.pattern_processor.filter_retired_predictions(
            session.predictions
        )
        # A purge is resumable, so a failed save is a retryable 503; the report
        # travels in the error so it is not lost.
        await _commit_session(session, operation="purge_patterns",
                              context={"purge_result": result})

    return PurgePatternsResponse(
        session_id=session_id,
        node_id=session.node_id,
        **result,
    )

@router.post("/{session_id}/clear-stm", response_model=STMClearedResponse)
async def clear_session_stm(session_id: str):
    """Clear the STM for a specific session"""
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found")

    # NOTE: With stateless processors, just clear session STM in Redis
    # No need to clear processor STM (processor doesn't hold state)
    cleared = await app_state.session_manager.clear_session_stm(session_id)

    if not cleared:
        raise HTTPException(404, detail=f"Session {session_id} not found")

    processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)
    await processor.publish_cleared(session_id=session_id, scope="stm")

    return {"status": "cleared", "session_id": session_id}


@router.post("/{session_id}/clear-all", response_model=AllClearedResponse)
async def clear_session_all_memory(session_id: str):
    """Clear all memory (STM and learned patterns) for a specific session"""
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)
    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found")

    # Clear the session's STM first. If that save fails, nothing durable has
    # happened yet and the client gets a retryable 503. The other order wiped
    # the node's learned patterns and then reported the failed save as a 404.
    cleared = await app_state.session_manager.clear_session_stm(session_id)
    if not cleared:
        raise HTTPException(404, detail=f"Session {session_id} not found")

    # Clear the node's learned memory. Idempotent, so a failure here is safe to
    # retry with the same request.
    # NO LOCK NEEDED - clear_all_memory is a database side-effect operation (clears LTM)
    processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)
    processor.clear_all_memory()
    # The node's own STM log went with its memory; record the clear globally.
    await processor.publish_cleared(session_id=session_id, scope="all")

    return {"status": "cleared", "session_id": session_id, "scope": "all"}


@router.post("/{session_id}/observe-sequence", response_model=ObservationSequenceResult)
async def observe_sequence_in_session(
    session_id: str,
    data: ObservationSequenceRequest
):
    """
    Process multiple observations in sequence within a session context.

    Provides bulk processing capabilities with options for:
    - Sequential processing with shared STM context
    - Isolated processing where each observation gets fresh STM
    - Auto-learning after each observation or at the end
    """
    from kato.api.schemas import ObservationSequenceResult
    from kato.services.kato_fastapi import app_state

    # Background heartbeat task to keep session alive during long operations
    async def _session_heartbeat(interval_seconds: int = 30):
        """
        Periodically extend session TTL during long-running operations.

        This ensures sessions don't expire mid-processing, even if the operation
        takes longer than the client timeout or session TTL.
        """
        try:
            while True:
                await asyncio.sleep(interval_seconds)
                try:
                    session = await app_state.session_manager.get_session(session_id)
                except StorageError as e:
                    # Redis could not answer this time; try again next beat.
                    logger.warning(f"Heartbeat: could not reach session {session_id}: {e.message}")
                    continue
                if session:
                    # get_session() with auto_extend=True extends the key's TTL
                    # (EXPIRE); it does not save the record.
                    logger.debug(f"Heartbeat: extended session {session_id}")
                else:
                    logger.warning(f"Heartbeat: session {session_id} no longer exists")
                    break
        except asyncio.CancelledError:
            logger.debug(f"Heartbeat cancelled for session {session_id}")
            raise

    # Get session lock for thread-safe operations
    lock = await app_state.session_manager.get_session_lock(session_id)
    if not lock:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    async with lock:
        # Get fresh session state inside the lock
        session = await app_state.session_manager.get_session(session_id)
        if not session:
            raise HTTPException(404, detail=f"Session {session_id} not found or expired")

        # Handle empty batch
        if not data.observations:
            return ObservationSequenceResult(
                status="completed",
                processor_id=session.node_id,
                observations_processed=0,
                initial_stm_length=len(session.stm),
                final_stm_length=len(session.stm),
                results=[],
                auto_learned_patterns=[],
                final_learned_pattern=None,
                isolated=data.clear_stm_between
            )

        # Get processor for this session
        processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)

        # NO PROCESSOR LOCK NEEDED (stateless processor)
        # Process entire sequence with stateless state chaining
        logger.debug(f"Processing sequence of {len(data.observations)} observations in session {session_id}")

        # Start heartbeat for large batches to prevent session expiration during long operations
        heartbeat_task = None
        if len(data.observations) > 50:  # Start heartbeat for batches >50 observations
            heartbeat_task = asyncio.create_task(_session_heartbeat(interval_seconds=30))
            logger.debug(f"Started session heartbeat for {len(data.observations)} observations")

        results = []
        initial_stm_length = len(session.stm)
        auto_learned_patterns = []
        auto_learn_refused_patterns = []
        # A learn the caller asked for (learn_after_each / learn_at_end) that
        # hits a retired pattern. The batch stops there, the session is saved as
        # far as it got, and then the error is raised as a 409 -- the state a
        # refused POST /learn leaves: the unlearned events are in the STM, so
        # un-retire followed by POST /learn finishes the job, and nothing
        # learned earlier in the batch is learned twice by a re-send.
        refused_learn: RetiredPatternError | None = None
        # Any other error that stops the batch part way (a store failing, say).
        # Patterns learned earlier in the batch are durable, so it is handled
        # after the loop: the session is saved as far as it got and the client
        # is told which patterns were learned and where to resume.
        batch_error: Exception | None = None
        observations_done = 0
        final_learned_pattern = None
        # STM operations to record in the node's distributed log, in order,
        # once the session save they belong to has succeeded.
        log_events: list[tuple] = []

        # Track current session state through sequence (stateless approach)
        current_state = session

        try:
            for i, obs_data in enumerate(data.observations):
                # Isolation: before each observation after the first, drop what
                # the STM holds together with the emotives and metadata
                # accumulated for it, so neither reaches a later pattern.
                if data.clear_stm_between and i > 0:
                    current_state.discard_stm()
                    logger.debug(f"Cleared STM and accumulators for isolated observation {i}")

                observation = _observation(
                    obs_data, obs_data.unique_id or f"seq-obs-{uuid.uuid4().hex}", 'sequence')

                try:
                    # Stateless observe() - pass current state, get new state back
                    result = await processor.observe(
                        observation,
                        session_state=current_state,
                        config=session.session_config
                    )
                except VectorDimensionError as e:
                    logger.error(f"Vector dimension error at observation {i} in session {session_id}: {e}")
                    raise _vector_dimension_error(e, observation_index=i) from e
                except Exception as e:
                    batch_error = e
                    break

                # Update current state with result (stateless chaining)
                current_state.apply_observe_result(result)
                log_events.append(("observe", observation, result))

                # Learn after each if requested
                if data.learn_after_each and current_state.stm:
                    events_in_stm = len(current_state.stm)
                    try:
                        pattern_name = await processor.learn(
                            session_state=current_state, config=session.session_config)
                    except RetiredPatternError as e:
                        e.context['observation_index'] = i
                        refused_learn = e
                        break
                    except Exception as e:
                        # The observation is in the STM; its learn did not happen.
                        # A pattern auto-learned by this observation is durable.
                        if result.get('auto_learned_pattern'):
                            auto_learned_patterns.append(result['auto_learned_pattern'])
                        observations_done = i + 1
                        batch_error = e
                        break
                    current_state.apply_learn_result()
                    auto_learned_patterns.append(pattern_name)
                    log_events.append(("learn", pattern_name, events_in_stm))

                # Track auto-learned patterns from auto-learning
                if result.get('auto_learned_pattern'):
                    auto_learned_patterns.append(result['auto_learned_pattern'])
                if result.get('auto_learn_refused_pattern'):
                    auto_learn_refused_patterns.append(result['auto_learn_refused_pattern'])

                observation_result = {
                    "status": "okay",
                    "sequence_position": i,
                    "stm_length": len(current_state.stm),
                    "time": current_state.time,
                    "unique_id": observation['unique_id'],
                    "auto_learned_pattern": result.get('auto_learned_pattern'),
                    "auto_learn_refused_pattern": result.get('auto_learn_refused_pattern'),
                }
                results.append(observation_result)
                observations_done = i + 1

            # Learn from final STM if requested and STM is not empty. Any failure
            # propagates: a learn that did not happen must not be reported as
            # "completed" (the STM would then be joined to the next sequence).
            if refused_learn is None and batch_error is None and data.learn_at_end and current_state.stm:
                events_in_stm = len(current_state.stm)
                try:
                    final_learned_pattern = await processor.learn(
                        session_state=current_state, config=session.session_config)
                except RetiredPatternError as e:
                    e.context['learn_at_end'] = True
                    refused_learn = e
                except Exception as e:
                    batch_error = e
                else:
                    current_state.apply_learn_result()
                    auto_learned_patterns.append(final_learned_pattern)
                    log_events.append(("learn", final_learned_pattern, events_in_stm))
                    logger.debug(f"Learned final pattern: {final_learned_pattern}")

            final_stm_length = len(current_state.stm)

        finally:
            # Always cancel the heartbeat task if it was started
            if heartbeat_task and not heartbeat_task.done():
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass
                logger.debug(f"Cancelled heartbeat for session {session_id}")

        if batch_error is not None and not auto_learned_patterns:
            # Nothing durable happened in this batch: leave the stored session
            # as it was, so the whole request can simply be sent again.
            raise batch_error

        # current_state is session itself: the loop above updated it in place.

        learned = {"learned_patterns": auto_learned_patterns} if auto_learned_patterns else None
        if batch_error is not None:
            # Patterns were learned before the batch failed. Save the session as
            # far as it got, so the client can resume after the last observation
            # processed instead of re-sending (and re-learning) the whole batch.
            try:
                saved = await app_state.session_manager.update_session(session)
            except StorageError:
                saved = False
            if saved:
                await _publish_sequence_events(processor, session, log_events)
            cause = getattr(batch_error, 'message', None) or str(batch_error)
            raise DataConsistencyError(
                resource_id=session_id,
                consistency_type="observe_sequence_interrupted",
                message=(f"observe-sequence stopped at observation {observations_done}: {cause}. "
                         "Patterns in context.persisted were already learned."),
                context={
                    "operation": "observe_sequence",
                    "persisted": learned,
                    "observations_processed": observations_done,
                    "resume_from_index": observations_done if saved else None,
                    "session_saved": saved,
                    "cause": cause,
                    "safe_recovery": [
                        "Re-send only the observations from resume_from_index on"
                        if saved else
                        "The session was not saved: POST /sessions/{id}/clear-stm, then "
                        "re-send the observations after the last one whose pattern is listed",
                    ],
                },
            ) from batch_error

        # Save updated session. If patterns were learned, a failed save says so
        # instead of inviting a re-send that would learn them again.
        await _commit_session(
            session,
            operation="observe_sequence",
            persisted=learned,
            safe_recovery=[
                "The session still holds the STM from before this batch",
                "POST /sessions/{id}/clear-stm, then re-send only the observations not yet learned",
            ],
            context={"observations_processed": observations_done},
        )
        await _publish_sequence_events(processor, session, log_events)

        if refused_learn is not None:
            # Saved first on purpose: see where refused_learn is declared.
            raise refused_learn

        return ObservationSequenceResult(
            status="completed",
            processor_id=session.node_id,
            observations_processed=len(data.observations),
            initial_stm_length=initial_stm_length,
            final_stm_length=final_stm_length,
            results=results,
            auto_learned_patterns=auto_learned_patterns,
            auto_learn_refused_patterns=auto_learn_refused_patterns,
            final_learned_pattern=final_learned_pattern,
            isolated=data.clear_stm_between
        )


@router.get("/{session_id}/predictions", response_model=PredictionsResponse)
async def get_session_predictions(
    session_id: str,
    unique_id: Annotated[str | None, Query(
        description=("An observation's unique_id (from its observe response): return the "
                     "predictions stored when that observation was made, instead of "
                     "predicting from the session's current STM. Stored for the session TTL."),
    )] = None,
):
    """Get predictions based on the session's current STM, or those stored for one observation"""
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)

    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    # Get node's processor (isolated per node) with session configuration
    processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)

    if unique_id:
        # Stored at observe time, keyed by the node: no session state is read
        # or written, so no lock. Retired patterns are filtered on the way out.
        result = await processor.get_predictions(
            session_state=session, config=session.session_config, unique_id=unique_id)
        if not result.predictions:
            raise HTTPException(
                404, detail=(f"No stored predictions for unique_id {unique_id}: the observation "
                             "made none, or they expired with the session TTL"))
        return PredictionsResponse(
            predictions=result.predictions,
            session_id=session_id,
            unique_id=unique_id,
            count=len(result.predictions),
        )

    lock = await app_state.session_manager.get_session_lock(session_id)
    if not lock:
        # Deleted or expired after the read above. Without this, async with None
        # raises AttributeError and the client gets a 500 instead of a 404.
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    async with lock:
        # NO PROCESSOR LOCK NEEDED (stateless processor)
        # Get predictions with session state - stateless call. The future
        # potentials and the chance posterior come back with the predictions
        # they were computed from; nothing is read off the node's shared
        # processor.
        result = await processor.get_predictions(
            session_state=session,
            config=session.session_config
        )

    return PredictionsResponse(
        predictions=result.predictions,
        future_potentials=result.future_potentials,
        chance_posterior=result.chance_posterior,
        ends_here=result.ends_here,
        session_id=session_id,
        count=len(result.predictions)
    )


@router.get("/{session_id}/percept-data", response_model=PerceptDataResponse)
async def get_session_percept_data(session_id: str):
    """
    Get percept data (input observation data) for a specific session.

    Returns the most recent observation data sent to this session via
    observe or observe_sequence calls. This data is session-isolated.

    Args:
        session_id: Session identifier

    Returns:
        Percept data and session metadata
    """
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)

    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    return {
        "percept_data": session.percept_data,
        "session_id": session_id,
        "node_id": session.node_id
    }


@router.get("/{session_id}/cognition-data", response_model=CognitionDataResponse)
async def get_session_cognition_data(session_id: str):
    """
    Get cognition data (processing outputs) for a specific session.

    Returns predictions and other cognitive processing results from this session.
    This data is session-isolated and reflects the session's most recent state.

    Args:
        session_id: Session identifier

    Returns:
        Cognition data including predictions, emotives, and symbols
    """
    from kato.services.kato_fastapi import app_state

    session = await app_state.session_manager.get_session(session_id)

    if not session:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    # Get processor to access cognition data
    processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)

    # Use processor's stateless get_cognition_data method
    cognition_data = processor.get_cognition_data(session)

    # Add predictions and time from session
    # session.predictions is a snapshot taken at observe time and may predate a
    # retirement, so it gets the same barrier as a freshly computed list.
    cognition_data['predictions'] = processor.pattern_processor.filter_retired_predictions(
        session.predictions
    )
    cognition_data['time'] = session.time

    return {
        "cognition_data": cognition_data,
        "session_id": session_id,
        "node_id": session.node_id
    }
