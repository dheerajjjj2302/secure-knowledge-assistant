"""HTTP route definitions."""

from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends

from app.audit.http import record_authenticated_audit
from app.auth.dependencies import get_current_principal
from app.auth.models import Principal

router = APIRouter()


class AuditDemoRequest(BaseModel):
    """User query only — no team or credentials."""

    query: str | None = Field(default=None, max_length=2000)


@router.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "healthy"}


@router.get("/me", tags=["auth"])
def read_current_principal(
    principal: Principal = Depends(get_current_principal),
) -> dict[str, str]:
    """Return the authenticated team (for verifying API key auth; not a production Q&A endpoint)."""
    return {"team": principal.team}


@router.post("/audit/demo", tags=["audit"])
def audit_demo(
    payload: AuditDemoRequest,
    principal: Principal = Depends(get_current_principal),
) -> dict[str, str]:
    """
    Record an explicit audit event with a user query (integration test helper).

    Also audited once by HTTP middleware without the POST body query.
    """
    record_authenticated_audit(
        principal=principal,
        tool="audit_demo",
        query=payload.query,
        outcome="success",
    )
    return {"status": "recorded"}