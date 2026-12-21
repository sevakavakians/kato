"""
Simple Session Middleware for FastAPI

This middleware handles session management for all requests,
enabling multi-user support with complete isolation.
"""

import logging
from typing import Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from kato.exceptions import KatoV2Exception

logger = logging.getLogger('kato.sessions.middleware')


class SessionMiddleware(BaseHTTPMiddleware):
    """
    FastAPI middleware for session management.

    Handles:
    - Session extraction from headers
    - Session validation
    - Session attachment to request state
    """

    def __init__(self, app):
        """
        Initialize session middleware.

        Args:
            app: FastAPI application
        """
        super().__init__(app)
        # Don't initialize session_manager here - let it be configured by the app
        self.session_manager = None

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Process request with session management.

        A KATO error raised here (a store that cannot answer, for instance)
        is turned into its structured response here. Exceptions raised inside
        a BaseHTTPMiddleware never reach the app's exception handlers, so
        without this they surfaced as a bare 500.
        """
        try:
            return await self._dispatch(request, call_next)
        except KatoV2Exception as exc:
            from kato.exceptions.handlers import kato_v2_exception_handler
            return await kato_v2_exception_handler(request, exc)

    async def _dispatch(self, request: Request, call_next: Callable) -> Response:

        # Get session manager from app state if not set
        if self.session_manager is None:
            # Access the app state through the app instance
            from kato.services.kato_fastapi import app_state
            self.session_manager = app_state.session_manager

        path = str(request.url.path)
        session_id = None

        # For session-specific endpoints, extract session ID from path
        # BUT exclude GET /sessions/{session_id} which is for session info retrieval
        if path.startswith('/sessions/') and path != '/sessions':
            parts = path.split('/')
            if len(parts) >= 3 and parts[2]:
                session_id = parts[2]

                # Skip validation for GET session info endpoint and exists check endpoint - let the endpoint handle it
                if (len(parts) == 3 and request.method == 'GET') or \
                   (len(parts) == 4 and parts[3] == 'exists' and request.method == 'GET'):
                    session_id = None  # Don't validate, let endpoint handle it
                else:
                    # Validate the session exists for session-scoped operations
                    session = await self.session_manager.get_session(session_id)
                    if not session:
                        return JSONResponse(
                            status_code=404,
                            content={
                                "error": {
                                    "code": "SESSION_NOT_FOUND",
                                    "message": f"Session {session_id} not found or expired",
                                    "context": {"session_id": session_id},
                                }
                            }
                        )

                # Attach session to request state (only if session_id is set)
                if session_id:
                    request.state.session = session
                    request.state.session_id = session_id
                    request.state.session_lock = await self.session_manager.get_session_lock(session_id)
        else:
            # For other endpoints, check for session ID in headers
            session_id = self._extract_session_id(request)
            if session_id:
                session = await self.session_manager.get_session(session_id)
                if session:
                    request.state.session = session
                    request.state.session_id = session_id
                    request.state.session_lock = await self.session_manager.get_session_lock(session_id)

        # Process request
        response = await call_next(request)

        # Add session ID to response headers if we have one
        if session_id:
            response.headers['X-Session-ID'] = session_id

        return response

    def _extract_session_id(self, request: Request) -> str | None:
        """
        Extract session ID from request.

        Checks:
        1. X-Session-ID header
        2. session_id cookie

        Args:
            request: FastAPI request

        Returns:
            Session ID if found, None otherwise
        """
        # Check header
        session_id = request.headers.get('X-Session-ID')
        if session_id:
            return session_id

        # Check cookie
        session_id = request.cookies.get('session_id')
        if session_id:
            return session_id

        return None
