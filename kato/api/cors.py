"""CORS policy, shared by the CORS middleware and the unhandled-error handler.

The handler for unhandled exceptions runs in Starlette's ServerErrorMiddleware,
which is always outside every user middleware -- including CORSMiddleware -- so
it adds the same headers itself. Keeping the policy here keeps the two in step.

allow_credentials must stay False while allow_origins is "*": Starlette reflects
the caller's Origin back when credentials are enabled, which makes every origin
a trusted origin for credentialed requests. KATO has no cookie or
browser-session auth, so nothing needs credentials.
"""

from starlette.requests import Request

ALLOW_ORIGINS = ["*"]
ALLOW_CREDENTIALS = False
ALLOW_METHODS = ["*"]
ALLOW_HEADERS = ["*"]


def cors_headers_for(request: Request) -> dict[str, str]:
    """The CORS headers CORSMiddleware would add to a simple response."""
    origin = request.headers.get("origin")
    if not origin:
        return {}
    if "*" in ALLOW_ORIGINS:
        return {"Access-Control-Allow-Origin": "*"}
    if origin in ALLOW_ORIGINS:
        return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
    return {}
