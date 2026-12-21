"""Item 114 (DECISION-092): intended differences from the base.

Every error answers {"error": {"code", "message", "context"}}: a body that was
{"detail": ...} now has no `detail` and an `error` instead, and the session
middleware's `session_id` moved into `error.context`. Statuses do not change.
"""
from equivalence import Allow

ALLOW = [
    Allow("api", "*", "/detail", change="removed",
          reason="error bodies no longer use FastAPI's detail"),
    Allow("api", "*", "/error", change="added",
          reason="the one error body: {code, message, context}"),
    Allow("api", "*-error-unknown-session", "/error/context", change="added",
          reason="SESSION_NOT_FOUND carries session_id in context"),
    Allow("api", "*-error-unknown-session", "/error/session_id", change="removed",
          reason="SESSION_NOT_FOUND carries session_id in context"),
]
