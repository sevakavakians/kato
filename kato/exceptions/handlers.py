"""
KATO Error Handlers

Provides structured error handling for FastAPI applications with
consistent response formats and logging.
"""

import logging
import math
import time
from typing import Any

from fastapi import HTTPException, Request, status

# Starlette 1.6 renamed HTTP_422_UNPROCESSABLE_ENTITY to
# HTTP_422_UNPROCESSABLE_CONTENT (matching the RFC) and deprecated the old
# spelling. Resolve once here so the module works either side of that change.
HTTP_422_UNPROCESSABLE = getattr(
    status, "HTTP_422_UNPROCESSABLE_CONTENT", None
) or status.HTTP_422_UNPROCESSABLE_ENTITY
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import OutOfMemoryError as RedisOutOfMemoryError
from starlette.exceptions import HTTPException as StarletteHTTPException

# Import from unified exceptions module
from kato.exceptions import (
    CircuitBreakerOpenError,
    ConcurrencyError,
    ConfigurationError,
    DatabaseConnectionError,
    DataConsistencyError,
    KatoBaseException,
    KatoTimeoutError,
    KatoV2Exception,
    RateLimitExceededError,
    ResourceExhaustedError,
    RetiredPatternError,
    SessionExpiredError,
    SessionLimitExceededError,
    SessionNotFoundError,
    StorageError,
    ValidationError,
)

logger = logging.getLogger('kato.exceptions.handlers')


def redis_refusal(exc: BaseException) -> StorageError | None:
    """A StorageError (503) for an error caused by Redis refusing a write, or None.

    With maxmemory-policy noeviction (config/redis.conf) a full Redis refuses
    every write that needs memory with OOM. Code that wraps the error
    (ObservationError, a learn's re-raise) keeps it as the cause or context,
    so the chain is searched. Only errors that would otherwise be an
    unexplained 500 are re-classified: a typed error that carries its own
    status (DataConsistencyError when part of the request was stored,
    RetiredPatternError, ...) keeps it.
    """
    seen: set[int] = set()
    link: BaseException | None = exc
    while link is not None and id(link) not in seen:
        seen.add(id(link))
        if isinstance(link, RedisOutOfMemoryError):
            return StorageError(
                storage_type="redis",
                operation="write",
                message=("Redis is full: it refuses writes once its memory reaches maxmemory. "
                         "Retry once Redis has room."),
                context={"cause": f"{type(link).__name__}: {link}", "raised_as": type(exc).__name__},
            )
        link = link.__cause__ or link.__context__
    return None


def create_error_response(
    error_code: str,
    message: str,
    status_code: int,
    context: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """The one error body: ``{"error": {"code", "message", "context"}}``.

    Every error KATO answers has this shape (KATO errors add ``type``,
    ``recoverable``, ``timestamp`` and, when they have them,
    ``recovery_suggestions``; see kato_v2_exception_handler).

    Args:
        error_code: Machine-readable error code
        message: Human-readable error message
        status_code: HTTP status code
        context: What the error is about (an object, empty when nothing more)
        headers: Response headers, e.g. those an HTTPException carries

    Returns:
        JSONResponse with the error body
    """
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": error_code, "message": message, "context": context or {}}},
        headers=headers,
    )


# HTTP status of each typed error; any other KatoV2Exception is a 500.
_STATUS_BY_TYPE = {
    SessionNotFoundError: status.HTTP_404_NOT_FOUND,
    SessionExpiredError: status.HTTP_410_GONE,
    SessionLimitExceededError: status.HTTP_429_TOO_MANY_REQUESTS,
    ConcurrencyError: status.HTTP_409_CONFLICT,
    DataConsistencyError: status.HTTP_500_INTERNAL_SERVER_ERROR,
    DatabaseConnectionError: status.HTTP_503_SERVICE_UNAVAILABLE,
    StorageError: status.HTTP_503_SERVICE_UNAVAILABLE,
    CircuitBreakerOpenError: status.HTTP_503_SERVICE_UNAVAILABLE,
    RateLimitExceededError: status.HTTP_429_TOO_MANY_REQUESTS,
    ValidationError: HTTP_422_UNPROCESSABLE,
    ConfigurationError: status.HTTP_500_INTERNAL_SERVER_ERROR,
    ResourceExhaustedError: status.HTTP_507_INSUFFICIENT_STORAGE,
    KatoTimeoutError: status.HTTP_504_GATEWAY_TIMEOUT,
    # Client-actionable: the caller retired this pattern and can un-retire it.
    RetiredPatternError: status.HTTP_409_CONFLICT,
}


async def kato_v2_exception_handler(request: Request, exc: KatoV2Exception) -> JSONResponse:
    """
    Handle KatoV2Exception subclasses: map each to its HTTP status.

    Args:
        request: FastAPI request object
        exc: the KatoV2Exception instance

    Returns:
        Structured JSON error response
    """
    # An untyped error (it would be a bare 500) caused by Redis refusing a
    # write is answered as the StorageError it is: a 503, safe to retry.
    if type(exc) not in _STATUS_BY_TYPE:
        exc = redis_refusal(exc) or exc

    # Log the error with appropriate level
    if exc.recoverable:
        logger.warning(f"Recoverable error in {request.url.path}: {exc.message}",
                      extra={"error_code": exc.error_code, "context": exc.context})
    else:
        logger.error(f"Non-recoverable error in {request.url.path}: {exc.message}",
                    extra={"error_code": exc.error_code, "context": exc.context})

    # Get appropriate status code
    http_status = _STATUS_BY_TYPE.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR)

    # Add recovery suggestions for specific error types
    recovery_suggestions = get_recovery_suggestions(exc)

    response_data = {
        "error": {
            "type": exc.__class__.__name__,
            "code": exc.error_code,
            "message": exc.message,
            "recoverable": exc.recoverable,
            "context": exc.context,
            "timestamp": exc.timestamp
        }
    }

    if recovery_suggestions:
        response_data["error"]["recovery_suggestions"] = recovery_suggestions

    # Add specific headers for certain error types
    headers = {}
    if isinstance(exc, RateLimitExceededError) and exc.retry_after:
        headers["Retry-After"] = str(int(exc.retry_after))
    elif isinstance(exc, CircuitBreakerOpenError) and exc.recovery_time:
        headers["Retry-After"] = str(int(exc.recovery_time))

    return JSONResponse(
        status_code=http_status,
        content=response_data,
        headers=headers
    )


def _json_safe(value: Any) -> Any:
    """`value` with NaN and the infinities as strings: JSON has no such numbers,
    so echoing one back in a 422's `input` failed and became a 500."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """A request that fails validation (422): VALIDATION_ERROR, one entry per problem.

    Each entry of ``context.validation_errors`` has ``loc`` (FastAPI's
    location list), ``field`` (the same, dotted), ``message``, ``type`` and,
    when FastAPI gives it, ``input``.
    """
    logger.warning(f"Validation error in {request.url.path}: {exc.errors()}")

    validation_errors = []
    for error in exc.errors():
        entry = {
            "loc": list(error["loc"]),
            "field": ".".join(str(x) for x in error["loc"]),
            "message": error["msg"],
            "type": error["type"],
        }
        if "input" in error:
            entry["input"] = error["input"]
        validation_errors.append(entry)

    return create_error_response(
        error_code="VALIDATION_ERROR",
        message="Request validation failed",
        status_code=HTTP_422_UNPROCESSABLE,
        context={"validation_errors": _json_safe(jsonable_encoder(validation_errors))},
    )


# Code of an HTTP error whose detail names none.
_CODE_BY_STATUS = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_ERROR",
    502: "BAD_GATEWAY",
    503: "SERVICE_UNAVAILABLE",
    504: "GATEWAY_TIMEOUT",
}


async def http_exception_handler(request: Request, exc: HTTPException | StarletteHTTPException) -> JSONResponse:
    """An HTTPException, or Starlette's own (unknown path, wrong method), in the one shape.

    A string detail is the ``message``, and the ``code`` follows the status.
    A dict detail names its own ``code`` and ``message``; its other keys are
    the ``context``. Headers the exception carries are kept.
    """
    logger.info(f"HTTP error {exc.status_code} in {request.url.path}: {exc.detail}")

    default_code = _CODE_BY_STATUS.get(exc.status_code, "HTTP_ERROR")
    if isinstance(exc.detail, dict):
        detail = dict(exc.detail)
        code = detail.pop("code", None) or default_code
        message = detail.pop("message", None) or str(exc.detail)
        context = jsonable_encoder(detail)
    else:
        code, message, context = default_code, str(exc.detail), {}

    return create_error_response(
        error_code=code,
        message=message,
        status_code=exc.status_code,
        context=context,
        headers=getattr(exc, "headers", None),
    )


async def untyped_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """An error with no status of its own: a 503 when a full Redis caused it, else a 500.

    Registered for KATO's own untyped errors (ObservationError, LearningError, ...)
    and for Redis's refusal of a write, so they are answered inside the app and
    the connection stays usable. The catch-all gives the same answer.
    """
    refusal = redis_refusal(exc)
    if refusal is not None:
        return await kato_v2_exception_handler(request, refusal)
    logger.error(f"Unexpected error in {request.url.path}: {str(exc)}", exc_info=exc)
    return create_error_response(
        error_code="INTERNAL_ERROR",
        message="An unexpected error occurred",
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        context={"exception_type": exc.__class__.__name__},
    )


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Handle exceptions no other handler takes.

    Args:
        request: FastAPI request object
        exc: Exception instance

    Returns:
        Generic error response
    """
    response = await untyped_error_handler(request, exc)
    # Starlette raises the exception again once this response is sent, and
    # uvicorn then closes the connection. Say so, or the client reuses it and
    # its next request is dropped without an answer.
    response.headers["Connection"] = "close"
    # This handler runs in Starlette's ServerErrorMiddleware, outside every user
    # middleware, so neither CORSMiddleware nor the trace middleware touches
    # its response. Add their headers here, or a browser sees a CORS failure
    # instead of the 500 and the trace id is lost.
    from kato.api.cors import cors_headers_for

    response.headers.update(cors_headers_for(request))
    trace_id = getattr(request.state, "trace_id", None) or request.headers.get("X-Trace-ID")
    if trace_id:
        response.headers["X-Trace-ID"] = trace_id
    return response


def get_recovery_suggestions(exc: KatoV2Exception) -> dict[str, Any]:
    """
    Get recovery suggestions for specific error types.

    Args:
        exc: the KatoV2Exception instance

    Returns:
        Dictionary with recovery suggestions
    """
    if isinstance(exc, SessionNotFoundError):
        return {
            "actions": [
                "Use observe endpoint with unique processor_id for isolation",
                "Check if the processor_id is correct",
                "Ensure consistent processor_id across related operations"
            ],
            "retry_recommended": False
        }

    elif isinstance(exc, SessionExpiredError):
        return {
            "actions": [
                "Use a new processor_id to start fresh",
                "Clear all memory if needed with /clear-all endpoint",
                "Check processor eviction TTL configuration"
            ],
            "retry_recommended": False
        }

    elif isinstance(exc, ConcurrencyError):
        return {
            "actions": [
                "Retry the operation after a short delay",
                "Use exponential backoff for retries",
                "Consider using optimistic locking"
            ],
            "retry_recommended": True,
            "retry_delay_seconds": 1.0
        }

    elif isinstance(exc, DatabaseConnectionError):
        return {
            "actions": [
                "Check database connectivity",
                "Verify database configuration",
                "Wait for database recovery"
            ],
            "retry_recommended": True,
            "retry_delay_seconds": 30.0
        }

    elif isinstance(exc, RateLimitExceededError):
        return {
            "actions": [
                "Reduce request rate",
                "Implement client-side rate limiting",
                "Use batch operations where possible"
            ],
            "retry_recommended": True,
            "retry_delay_seconds": exc.retry_after or 60.0
        }

    elif isinstance(exc, CircuitBreakerOpenError):
        return {
            "actions": [
                "Wait for service recovery",
                "Check service health endpoints",
                "Use fallback mechanisms if available"
            ],
            "retry_recommended": True,
            "retry_delay_seconds": exc.recovery_time or 60.0
        }

    elif isinstance(exc, ValidationError):
        return {
            "actions": [
                f"Fix the '{exc.field_name}' field value",
                f"Ensure value meets requirement: {exc.validation_rule}",
                "Check API documentation for valid formats"
            ],
            "retry_recommended": False
        }

    elif isinstance(exc, ResourceExhaustedError):
        return {
            "actions": [
                "Wait for resources to become available",
                "Reduce resource usage",
                "Contact administrator for capacity increases"
            ],
            "retry_recommended": True,
            "retry_delay_seconds": 30.0
        }

    elif isinstance(exc, KatoTimeoutError):
        return {
            "actions": [
                "Retry with increased timeout",
                "Break operation into smaller chunks",
                "Check network connectivity"
            ],
            "retry_recommended": True,
            "retry_delay_seconds": 5.0
        }

    elif isinstance(exc, StorageError):
        # Raised only where nothing durable happened or a retry is safe.
        return {
            "actions": [
                "Retry the same request; it is safe to repeat",
                "If it keeps failing, check the storage service named in context.storage_type"
            ],
            "retry_recommended": True,
            "retry_delay_seconds": 1.0
        }

    elif isinstance(exc, DataConsistencyError):
        # Part of the request took effect and part did not; a blind re-send
        # would apply the durable part twice.
        actions = ["Do not re-send the request unchanged; context.persisted lists what took effect"]
        safe_recovery = exc.context.get("safe_recovery")
        if isinstance(safe_recovery, list):
            actions.extend(safe_recovery)
        elif safe_recovery:
            actions.append(safe_recovery)
        return {
            "actions": actions,
            "retry_recommended": False
        }

    return {}


def setup_error_handlers(app):
    """
    Setup error handlers for a FastAPI application.

    MUST be called at import time, immediately after the FastAPI app is
    constructed -- NOT from a startup/lifespan hook. Starlette builds its
    middleware stack on the first ``__call__`` (which is the lifespan scope)
    and ``build_middleware_stack()`` copies ``app.exception_handlers`` into a
    fresh dict. Handlers registered after that point are silently ignored, so
    a registration inside the ``lifespan`` context manager is a no-op.

    Every error then has one body, ``{"error": {"code", "message", "context"}}``:
    KATO errors, HTTPException (FastAPI's and Starlette's), request validation
    and the catch-all 500.

    Args:
        app: FastAPI application instance
    """
    # KATO custom exceptions -> mapped status codes + structured body
    app.add_exception_handler(KatoV2Exception, kato_v2_exception_handler)

    # KATO's untyped errors, and a write refused by a full Redis. Without these
    # they reach the catch-all, which costs the client its connection.
    app.add_exception_handler(KatoBaseException, untyped_error_handler)
    app.add_exception_handler(RedisOutOfMemoryError, untyped_error_handler)

    # Catch-all: structured 500 without leaking a traceback to the client
    app.add_exception_handler(Exception, generic_exception_handler)

    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)

    logger.info("Error handlers configured")


# Context managers for error handling

class ErrorContext:
    """Context manager for enriched error handling"""

    def __init__(self, operation: str, resource_id: str = None, **kwargs):
        self.operation = operation
        self.resource_id = resource_id
        self.context = kwargs
        self.start_time = None

    def __enter__(self):
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type, exc_val, _exc_tb):
        if exc_type and issubclass(exc_type, KatoV2Exception):
            # Enrich existing KATO exception with context
            exc_val.context.update({
                "operation": self.operation,
                "resource_id": self.resource_id,
                "duration_seconds": time.time() - self.start_time,
                **self.context
            })
        elif exc_type and not issubclass(exc_type, KatoV2Exception):
            # Wrap non-KATO exceptions
            logger.error(f"Non-KATO exception in {self.operation}: {exc_val}", exc_info=True)

        return False  # Don't suppress exceptions
