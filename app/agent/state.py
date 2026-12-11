"""LangGraph agent state definition."""

from __future__ import annotations

from typing import Literal, TypedDict

from app.llm.models import Citation
from app.retrieval.models import EvidenceItem

AgentIntent = Literal["search", "list_sources", "get_document_section", "unsupported"]


class AgentState(TypedDict, total=False):
    """Typed graph state (no secrets; principal stored as stable identifiers)."""

    original_query: str
    current_query: str
    principal_team: str
    principal_key_id: str
    intent: AgentIntent
    route_doc_id: str
    route_section_id: str
    retrieved_evidence: list[EvidenceItem]
    evidence_relevant: bool
    grade_reason: str
    supporting_evidence_ids: list[str]
    rewrite_count: int
    rewritten_query: str
    answer: str
    citations: list[Citation]
    abstained: bool
    error: str | None
    source_list: dict | None
    document_section: dict | None