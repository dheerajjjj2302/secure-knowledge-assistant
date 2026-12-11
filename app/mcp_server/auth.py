"""API-key authentication for the MCP Streamable HTTP transport."""

from __future__ import annotations

import json
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import Receive, Scope, Send

from app.auth.api_keys import get_principal
from app.auth.context import set_principal
from app.auth.errors import AuthenticationError
from app.auth.models import Principal
from app.audit.logger import record_audit_event

API_KEY_HEADER = "x-api-key"
MCP_TRANSPORT_AUDIT_TOOL = "mcp_transport"


def resolve_principal_from_api_key(api_key: str | None) -> Principal:
    """Resolve a principal using the same registry as the REST API."""
    return get_principal(api_key)


def _headers_from_scope(scope: Scope) -> dict[str, str]:
    raw = scope.get("headers") or []
    return {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in raw}


def extract_api_key_from_scope(scope: Scope) -> str | None:
    if scope.get("type") != "http":
        return None
    return _headers_from_scope(scope).get(API_KEY_HEADER)


def extract_api_key_from_request(request: Request) -> str | None:
    return request.headers.get("X-API-Key") or request.headers.get("x-api-key")


def _unauthorized_response() -> Response:
    return JSONResponse(
        {"detail": "Authentication required"},
        status_code=401,
    )


class ApiKeyAuthMiddleware(BaseHTTPMiddleware):
    """Require ``X-API-Key`` on every HTTP request before the MCP transport runs."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        try:
            principal = resolve_principal_from_api_key(extract_api_key_from_request(request))
        except AuthenticationError:
            record_audit_event(None, MCP_TRANSPORT_AUDIT_TOOL, None, "auth_denied")
            return _unauthorized_response()

        set_principal(principal)
        try:
            return await call_next(request)
        finally:
            set_principal(None)


async def send_json_error(send: Send, *, status_code: int, payload: dict[str, Any]) -> None:
    """Helper for tests that assert transport-level auth failures."""
    body = json.dumps(payload).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    await send({"type": "http.response.body", "body": body})