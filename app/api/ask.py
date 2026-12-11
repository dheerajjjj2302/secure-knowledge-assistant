"""POST /ask handler."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.agent.models import AgentRunResult
from app.agent.runner import run_agent
from app.api.schemas import AskCitationResponse, AskRequest, AskResponse
from app.audit.http import record_authenticated_audit
from app.auth.dependencies import get_current_principal
from app.auth.models import Principal
from app.config import get_settings
from app.llm.models import Citation

_logger = logging.getLogger(__name__)

router = APIRouter(tags=["knowledge"])


@router.post(
    "/ask",
    response_model=AskResponse,
    responses={
        401: {"description": "Missing or invalid API key"},
        422: {"description": "Invalid or empty query"},
        500: {"description": "Internal server error"},
    },
    summary="Ask a grounded knowledge question",
    description=(
        "Runs the LangGraph agent for the authenticated principal. "
        "Requires the `X-API-Key` header. Team is never taken from the request body."
    ),
)
def ask_question(
    payload: AskRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
) -> AskResponse:
    settings = get_settings()
    try:
        result = run_agent(
            payload.query,
            principal,
            settings=settings,
            record_audit=False,
        )
    except Exception:
        _logger.exception("ASK agent invocation failed")
        record_authenticated_audit(
            principal=principal,
            tool="ask",
            query=payload.query,
            outcome="error",
        )
        request.state.skip_middleware_audit = True
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error",
        ) from None

    if result.error and result.error not in {"grading_failed", "rewrite_failed", "answer_failed"}:
        record_authenticated_audit(
            principal=principal,
            tool="ask",
            query=_audit_query(result),
            outcome="error",
        )
        request.state.skip_middleware_audit = True
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error",
        )

    response = _to_ask_response(result, refusal_message=settings.refusal_message)
    record_authenticated_audit(
        principal=principal,
        tool="ask",
        query=_audit_query(result),
        outcome=_audit_outcome(response),
    )
    request.state.skip_middleware_audit = True
    return response


def _to_ask_response(result: AgentRunResult, *, refusal_message: str) -> AskResponse:
    if result.intent != "search":
        return AskResponse(answer=refusal_message, citations=[], abstained=True)

    return AskResponse(
        answer=result.answer,
        citations=[_citation_to_api(item) for item in result.citations],
        abstained=result.abstained,
    )


def _citation_to_api(citation: Citation) -> AskCitationResponse:
    section = citation.subsection_title or citation.section_title
    return AskCitationResponse(
        doc_id=citation.doc_id,
        document_title=citation.document_title,
        section=section,
        version=citation.version,
    )


def _audit_query(result: AgentRunResult) -> str:
    if result.rewrite_count:
        return f"{result.original_query};rewritten=1"
    return result.original_query


def _audit_outcome(response: AskResponse) -> str:
    return "not_found" if response.abstained else "success"