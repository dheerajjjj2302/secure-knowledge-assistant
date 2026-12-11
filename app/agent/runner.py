"""Agent entry point."""

from __future__ import annotations

import logging

from app.agent.deps import AgentDependencies, default_agent_dependencies
from app.agent.graph import build_agent_graph
from app.agent.models import AgentRunResult
from app.agent.state import AgentState
from app.audit.logger import record_audit_event
from app.auth.authorization import is_valid_principal_team
from app.auth.models import Principal
from app.config import Settings, get_settings
from app.documents.models import DocumentSectionResult, SourceListDenied, SourceListResult
from app.llm.models import Citation

_logger = logging.getLogger(__name__)

AUDIT_TOOL = "run_agent"


def run_agent(
    query: str,
    principal: Principal,
    *,
    deps: AgentDependencies | None = None,
    settings: Settings | None = None,
    record_audit: bool = True,
) -> AgentRunResult:
    """Execute the LangGraph agent for an authenticated principal."""
    settings = settings or get_settings()
    normalized = " ".join(query.split())
    deps = deps or default_agent_dependencies(settings)
    graph = build_agent_graph(deps, settings)

    initial: AgentState = {
        "original_query": normalized,
        "current_query": normalized,
        "principal_team": principal.team,
        "principal_key_id": principal.key_id,
        "rewrite_count": 0,
        "abstained": True,
        "citations": [],
    }

    if not is_valid_principal_team(principal.team):
        result = AgentRunResult(
            original_query=normalized,
            intent="unsupported",
            answer=settings.refusal_message,
            abstained=True,
        )
        if record_audit:
            record_audit_event(None, AUDIT_TOOL, normalized or None, "denied")
        return result

    try:
        final_state = graph.invoke(initial, config={"recursion_limit": 12})
    except Exception:
        _logger.exception("Agent graph execution failed")
        if record_audit:
            record_audit_event(principal.team, AUDIT_TOOL, normalized, "error")
        return AgentRunResult(
            original_query=normalized,
            intent="search",
            answer=settings.refusal_message,
            abstained=True,
            error="graph_failed",
        )

    result = _state_to_result(final_state, settings)
    if record_audit:
        record_audit_event(
            principal.team,
            AUDIT_TOOL,
            _audit_query_payload(result),
            _audit_outcome(result),
        )
    return result


def _state_to_result(state: dict, settings: Settings) -> AgentRunResult:
    source_list_raw = state.get("source_list")
    document_section_raw = state.get("document_section")
    source_list = None
    document_section = None

    if source_list_raw:
        if source_list_raw.get("outcome") == "denied":
            source_list = SourceListDenied.model_validate(source_list_raw)
        else:
            source_list = SourceListResult.model_validate(source_list_raw)

    if document_section_raw:
        document_section = DocumentSectionResult.model_validate(document_section_raw)

    citations_raw = state.get("citations") or []
    citations = [
        Citation.model_validate(item) if isinstance(item, dict) else item for item in citations_raw
    ]

    return AgentRunResult(
        original_query=state.get("original_query", ""),
        intent=state.get("intent", "search"),  # type: ignore[arg-type]
        answer=state.get("answer") or settings.refusal_message,
        citations=citations,
        abstained=bool(state.get("abstained", True)),
        rewrite_count=int(state.get("rewrite_count", 0)),
        rewritten_query=state.get("rewritten_query"),
        source_list=source_list,
        document_section=document_section,
        error=state.get("error"),
    )


def _audit_query_payload(result: AgentRunResult) -> str:
    base = result.original_query
    if result.rewrite_count:
        return f"{base};rewritten=1"
    return base


def _audit_outcome(result: AgentRunResult) -> str:
    if result.error:
        return "error"
    if result.intent in {"list_sources", "get_document_section"} and not result.abstained:
        return "success"
    if result.abstained:
        return "not_found"
    return "success"