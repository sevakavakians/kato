"""Guards for KATO's structured error handling.

Background: ``setup_error_handlers(app)`` used to be called from a startup
hook. Starlette builds its middleware stack on the first ``__call__`` -- which
is the lifespan scope -- and
``build_middleware_stack()`` copies ``app.exception_handlers`` into a fresh
dict. Anything registered after that point is silently ignored, so every
handler in ``kato/exceptions/handlers.py`` was dead in production and KATO
exceptions escaped as plain ``500 Internal Server Error``.

These tests pin both halves of the fix: that registration happens at import
time, and that the handlers behave as intended once registered.
"""

from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from redis.exceptions import OutOfMemoryError

from kato.exceptions import KatoV2Exception, LearningError, ObservationError, SessionNotFoundError, ValidationError
from kato.exceptions.handlers import setup_error_handlers


def test_handlers_are_registered_at_import_time():
    """The real app must carry its handlers before any startup hook runs.

    This is the regression guard: move ``setup_error_handlers(app)`` into
    ``_startup()`` (or the ``lifespan`` context manager) and this fails, because
    at import time the app's handler map would not yet contain them.
    """
    from kato.services.kato_fastapi import app

    assert KatoV2Exception in app.exception_handlers, (
        "KatoV2Exception handler missing -- it must be registered at module "
        "scope, not from a startup/lifespan hook (Starlette snapshots the "
        "handler map when it builds the middleware stack)."
    )
    assert Exception in app.exception_handlers, (
        "Catch-all Exception handler missing; unhandled errors would return a "
        "plain-text 500 and could leak a traceback."
    )


def _app_with_handlers() -> FastAPI:
    app = FastAPI()
    setup_error_handlers(app)

    @app.get("/session-missing")
    async def session_missing():
        raise SessionNotFoundError("nope")

    @app.get("/invalid")
    async def invalid():
        raise ValidationError(
            message="bad",
            field_name="strings",
            field_value=1,
            validation_rule="must be str",
        )

    @app.get("/http-404")
    async def http_404():
        raise HTTPException(status_code=404, detail="plain not found")

    @app.get("/boom")
    async def boom():
        raise RuntimeError("unexpected")

    return app


def test_late_registration_is_ignored():
    """Document the failure mode the fix exists for.

    Registering from the lifespan context manager must NOT work: Starlette
    builds its middleware stack in ``__call__`` *before* it dispatches the
    lifespan scope, so ``build_middleware_stack()`` has already snapshotted an
    empty handler map by the time the lifespan body runs. If a future Starlette
    makes it work, this test tells us the guard above is no longer load-bearing.
    """
    @asynccontextmanager
    async def register_handlers_late(app: FastAPI):
        setup_error_handlers(app)
        yield

    # lifespan= is a constructor argument, so the app is built first and the
    # route registered after; routes resolve at request time, so that is fine.
    app = FastAPI(lifespan=register_handlers_late)

    @app.get("/boom")
    async def boom():
        raise KatoV2Exception("late", error_code="LATE")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")

    assert response.status_code == 500
    assert "error" not in response.text, (
        "Handlers registered from the lifespan unexpectedly fired; revisit "
        "test_handlers_are_registered_at_import_time."
    )


@pytest.mark.parametrize(
    "path,expected_status,expected_code",
    [
        ("/session-missing", 404, "SESSION_NOT_FOUND"),
        ("/invalid", 422, "VALIDATION_ERROR"),
    ],
)
def test_kato_exceptions_map_to_their_status(path, expected_status, expected_code):
    """KATO exceptions get their mapped status and a structured body."""
    with TestClient(_app_with_handlers(), raise_server_exceptions=False) as client:
        response = client.get(path)

    assert response.status_code == expected_status
    body = response.json()
    assert body["error"]["code"] == expected_code


def test_http_exception_has_the_one_error_shape():
    """An HTTPException answers ``{"error": {"code", "message", "context"}}``
    like every other error (item 114): its code follows the status."""
    with TestClient(_app_with_handlers(), raise_server_exceptions=False) as client:
        response = client.get("/http-404")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "NOT_FOUND", "message": "plain not found", "context": {}}}


def test_unexpected_exception_does_not_leak_detail():
    """The catch-all returns a generic message, not the exception text."""
    with TestClient(_app_with_handlers(), raise_server_exceptions=False) as client:
        response = client.get("/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "unexpected" not in body["error"]["message"].lower() or \
        body["error"]["message"] == "An unexpected error occurred"


def _refused_write():
    """An ObservationError caused by a full Redis, as process_observation wraps it."""
    try:
        try:
            raise OutOfMemoryError("command not allowed when used memory > 'maxmemory'.")
        except OutOfMemoryError as e:
            raise ObservationError("Failed to process observation") from e
    except ObservationError as wrapped:
        return wrapped


@pytest.mark.parametrize("error, status, code", [
    (ObservationError("x"), 500, "INTERNAL_ERROR"),
    (LearningError("x"), 500, "INTERNAL_ERROR"),
    (_refused_write(), 503, "STORAGE_ERROR"),
    (OutOfMemoryError("command not allowed when used memory > 'maxmemory'."), 503, "STORAGE_ERROR"),
])
def test_katos_untyped_errors_are_answered_inside_the_app(error, status, code):
    """Raised again after its answer, an error makes uvicorn close the connection,
    and the client's next request on it is dropped. TestClient raises whatever
    leaves the app, so an answer here means that nothing did."""
    app = _app_with_handlers()

    @app.get("/untyped")
    async def untyped():
        raise error

    with TestClient(app, raise_server_exceptions=True) as client:
        response = client.get("/untyped")
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert response.headers.get("connection") != "close"


def test_the_catch_all_tells_the_client_that_the_connection_closes():
    with TestClient(_app_with_handlers(), raise_server_exceptions=False) as client:
        assert client.get("/boom").headers["connection"] == "close"
        assert client.get("/invalid").headers.get("connection") != "close"


def test_a_structured_detail_names_its_code_and_context():
    """A dict detail gives its own code and message; the rest is the context."""
    app = FastAPI()
    setup_error_handlers(app)

    @app.get("/config-400")
    async def config_400():
        raise HTTPException(status_code=400, detail={
            "code": "INVALID_CONFIGURATION", "message": "Configuration validation failed",
            "validation_errors": {"recall_threshold": "too high"}})

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/config-400")

    assert response.status_code == 400
    assert response.json() == {"error": {
        "code": "INVALID_CONFIGURATION", "message": "Configuration validation failed",
        "context": {"validation_errors": {"recall_threshold": "too high"}}}}


def test_starlette_errors_have_the_one_error_shape():
    """An unknown path and a wrong method, which Starlette raises itself."""
    with TestClient(_app_with_handlers(), raise_server_exceptions=False) as client:
        missing = client.get("/no/such/path")
        wrong = client.delete("/http-404")

    assert missing.status_code == 404 and missing.json()["error"]["code"] == "NOT_FOUND"
    assert wrong.status_code == 405 and wrong.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def _recorded_requests(path: str) -> dict:
    """Requests the middleware recorded for `path`, as {status: count}."""
    from kato.monitoring.instrument import request_op
    from kato.monitoring.recorder import RecorderState

    state = RecorderState()
    state.drain()
    op = request_op('GET', path)
    return {labels[1]: n for (name, labels), n in state.counters.items()
            if name == 'requests' and labels[0] == op}


def test_an_unhandled_error_is_recorded_in_the_request_metrics():
    """A 500 from the catch-all handler must reach the request metrics.

    Such an exception passes through ``metrics_middleware`` on its way out,
    and is answered by ServerErrorMiddleware outside it. Its error branch once
    called the collector with the wrong keywords, the TypeError was swallowed,
    and every 500 was missing from the request metrics. The request is recorded
    under its route's operation, which also proves the middleware sees the
    route the router matched.
    """
    from kato.monitoring import recorder
    from kato.services import kato_fastapi

    path = "/__test_unhandled_error_metrics"

    async def boom():
        raise RuntimeError("unexpected")

    recorder._reset_for_tests()
    kato_fastapi.app.add_api_route(path, boom, methods=["GET"])
    try:
        # No `with`: the lifespan (and its monitor loop) is not started.
        client = TestClient(kato_fastapi.app, raise_server_exceptions=False)
        response = client.get(path)
    finally:
        kato_fastapi.app.router.routes[:] = [
            r for r in kato_fastapi.app.router.routes if getattr(r, 'path', None) != path
        ]

    assert response.status_code == 500
    assert _recorded_requests(path) == {'500': 1}


def test_a_handled_error_is_recorded_once_with_its_own_status():
    """A typed error becomes a response inside the app, so it is recorded on
    the middleware's normal path with its real status, not as a 500."""
    from kato.monitoring import recorder
    from kato.services import kato_fastapi

    path = "/__test_handled_error_metrics"

    async def conflict():
        raise HTTPException(status_code=409, detail="conflict")

    recorder._reset_for_tests()
    kato_fastapi.app.add_api_route(path, conflict, methods=["GET"])
    try:
        client = TestClient(kato_fastapi.app, raise_server_exceptions=False)
        response = client.get(path)
    finally:
        kato_fastapi.app.router.routes[:] = [
            r for r in kato_fastapi.app.router.routes if getattr(r, 'path', None) != path
        ]

    assert response.status_code == 409
    assert _recorded_requests(path) == {'409': 1}
