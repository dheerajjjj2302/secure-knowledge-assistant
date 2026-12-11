"""FastAPI integration helpers for audit logging."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.audit.logger import Outcome, record_audit_event
from app.auth.models import Principal

_EXEMPT_PATHS = frozenset(
    {
        "/",
        "/health",
        "/docs",
        "/redoc",
        "/openapi.json",
    }
)


def record_authenticated_audit(
    principal: Principal,
    tool: str,
    query: str | None,
    outcome: Outcome | str,
) -> None:
    """Explicit audit entry for handlers (retrieval/MCP can call :func:`record_audit_event` similarly)."""
    record_audit_event(principal.team, tool, query, outcome)


def _outcome_from_status(status_code: int) -> Outcome | str:
    if status_code == 401:
        return "auth_denied"
    if status_code == 403:
        return "denied"
    if status_code == 404:
        return "not_found"
    if status_code >= 500:
        return "error"
    if status_code >= 400:
        return "failed"
    return "success"


class AuditMiddleware(BaseHTTPMiddleware):
    """Record one audit event per HTTP request (no headers or credentials)."""

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in _EXEMPT_PATHS:
            return await call_next(request)

        response = await call_next(request)

        if getattr(request.state, "skip_middleware_audit", False):
            return response

        principal: Principal | None = getattr(request.state, "principal", None)
        team = principal.team if principal is not None else "unknown"
        outcome = _outcome_from_status(response.status_code)

        if response.status_code == 401:
            team = "unknown"

        query = request.query_params.get("q")
        tool = f"{request.method} {request.url.path}"

        record_audit_event(team=team, tool=tool, query=query, outcome=outcome)
        return response