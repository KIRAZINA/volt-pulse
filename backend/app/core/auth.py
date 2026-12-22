"""Optional single-token API authentication.

When ``API_TOKEN`` is configured, every ``/api/v1/*`` request except the
readiness probe must present the token as ``Authorization: Bearer <token>`` or
``X-API-Key: <token>``. Header values are compared in constant time and are
never logged.
"""

from __future__ import annotations

import hmac

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

PROTECTED_PREFIX = "/api/v1/"
PUBLIC_API_PATHS = frozenset({"/api/v1/health"})
UNAUTHORIZED_BODY = {"detail": "Unauthorized"}


def _candidate_tokens(headers: Headers) -> list[str]:
    """Extract accepted token values from the supported auth headers."""
    candidates: list[str] = []
    authorization = headers.get("authorization")
    if authorization:
        scheme, separator, credential = authorization.partition(" ")
        if separator and scheme.lower() == "bearer":
            token = credential.strip()
            if token:
                candidates.append(token)
    api_key = headers.get("x-api-key")
    if api_key:
        token = api_key.strip()
        if token:
            candidates.append(token)
    return candidates


def _token_matches(candidate: str, expected: str) -> bool:
    """Compare tokens in constant time using UTF-8 bytes."""
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def is_protected_path(path: str) -> bool:
    """Return whether ``path`` requires authentication when a token is set."""
    return path.startswith(PROTECTED_PREFIX) and path not in PUBLIC_API_PATHS


class ApiTokenMiddleware:
    """Require the configured API token on protected API v1 requests."""

    def __init__(self, app: ASGIApp, *, api_token: str | None) -> None:
        self.app = app
        cleaned = api_token.strip() if isinstance(api_token, str) else ""
        self._api_token = cleaned or None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self._api_token is None:
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        if not is_protected_path(path):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        if not any(
            _token_matches(candidate, self._api_token) for candidate in _candidate_tokens(headers)
        ):
            response = JSONResponse(
                status_code=401,
                content=UNAUTHORIZED_BODY,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
