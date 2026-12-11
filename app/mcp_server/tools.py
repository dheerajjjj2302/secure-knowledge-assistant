"""MCP tool handlers delegating to Phase 6 and Phase 7 services."""

from __future__ import annotations

import logging
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.auth.context import require_principal_context
from app.auth.models import Principal
from app.config import Settings, get_settings
from app.documents.catalog import KnowledgeCatalog, get_knowledge_catalog
from app.documents.constants import GENERIC_NOT_FOUND_MESSAGE
from app.documents.section_access import get_document_section
from app.documents.sources import list_sources
from app.retrieval.errors import RetrievalDependencyError
from app.retrieval.models import EvidenceItem, SearchKnowledgeResult
from app.retrieval.service import search_knowledge

_logger = logging.getLogger(__name__)

MAX_QUERY_LENGTH = 2000
MIN_TOP_K = 1
MAX_TOP_K = 20
MAX_SNIPPET_CHARS = 1500

FORBIDDEN_TOOL_ARGUMENT_KEYS = frozenset(
    {
        "team",
        "principal",
        "principal_team",
        "role",
        "api_key",
        "api-key",
        "x_api_key",
        "impersonate",
    }
)


class SearchKnowledgeInput(BaseModel):
    """Arguments for semantic search over authorized knowledge chunks."""

    query: str = Field(
        ...,
        description="Natural-language question or keywords (team cannot be supplied here).",
        max_length=MAX_QUERY_LENGTH,
    )
    top_k: int = Field(
        default=5,
        ge=MIN_TOP_K,
        le=MAX_TOP_K,
        description="Maximum number of reranked snippets to return (1–20).",
    )

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("query must not be empty")
        return normalized


class SearchKnowledgeHit(BaseModel):
    doc_id: str
    title: str
    section: str
    version: str
    team: str
    date: str
    snippet: str


class SearchKnowledgeOutput(BaseModel):
    query: str
    outcome: Literal["success", "not_found", "denied", "error"]
    results: list[SearchKnowledgeHit] = Field(default_factory=list)


class GetDocumentSectionInput(BaseModel):
    doc_id: str = Field(..., description="Stable document identifier (slug).")
    section_id: str = Field(..., description="Section slug (derived from the heading).")


class GetDocumentSectionOutput(BaseModel):
    status_code: Literal[200, 404]
    message: str
    document: dict[str, Any] | None = None
    section: dict[str, Any] | None = None


class ListSourcesOutput(BaseModel):
    principal_team: str | None = None
    total: int
    sources: list[dict[str, Any]]
    outcome: Literal["success", "denied"] = "success"
    message: str | None = None


def assert_no_identity_override(arguments: dict[str, Any] | None) -> None:
    if not arguments:
        return
    forbidden = FORBIDDEN_TOOL_ARGUMENT_KEYS.intersection(arguments)
    if forbidden:
        raise ValueError(f"Unsupported arguments: {', '.join(sorted(forbidden))}")


def invoke_search_knowledge(
    payload: SearchKnowledgeInput,
    *,
    principal: Principal | None = None,
    settings: Settings | None = None,
    catalog: KnowledgeCatalog | None = None,
    **search_overrides: Any,
) -> SearchKnowledgeOutput:
    principal = principal or require_principal_context()
    _ = catalog
    settings = settings or get_settings()
    try:
        result = search_knowledge(
            payload.query,
            principal,
            top_k=payload.top_k,
            settings=settings,
            **search_overrides,
        )
    except RetrievalDependencyError:
        _logger.exception("MCP search_knowledge dependency failure")
        return SearchKnowledgeOutput(query=payload.query, outcome="error", results=[])
    return _search_result_to_output(result)


def invoke_get_document_section(
    payload: GetDocumentSectionInput,
    *,
    principal: Principal | None = None,
    settings: Settings | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> GetDocumentSectionOutput:
    principal = principal or require_principal_context()
    settings = settings or get_settings()
    catalog = catalog or get_knowledge_catalog(settings)
    result = get_document_section(
        payload.doc_id,
        payload.section_id,
        principal,
        catalog=catalog,
        settings=settings,
        record_audit=True,
    )
    dumped = result.model_dump(mode="json")
    return GetDocumentSectionOutput(
        status_code=dumped["status_code"],
        message=dumped["message"] or ("" if dumped["status_code"] == 200 else GENERIC_NOT_FOUND_MESSAGE),
        document=dumped.get("document"),
        section=dumped.get("section"),
    )


def invoke_list_sources(
    *,
    principal: Principal | None = None,
    settings: Settings | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> ListSourcesOutput:
    principal = principal or require_principal_context()
    settings = settings or get_settings()
    catalog = catalog or get_knowledge_catalog(settings)
    result = list_sources(principal, catalog=catalog, settings=settings, record_audit=True)
    if getattr(result, "outcome", None) == "denied":
        return ListSourcesOutput(
            principal_team=None,
            total=0,
            sources=[],
            outcome="denied",
            message="Access denied",
        )
    return ListSourcesOutput(
        principal_team=result.principal_team,
        total=result.total,
        sources=[item.model_dump(mode="json") for item in result.sources],
        outcome="success",
    )


def _search_result_to_output(result: SearchKnowledgeResult) -> SearchKnowledgeOutput:
    return SearchKnowledgeOutput(
        query=result.query,
        outcome=result.outcome,
        results=[_evidence_to_hit(item) for item in result.evidence],
    )


def _evidence_to_hit(item: EvidenceItem) -> SearchKnowledgeHit:
    section = item.section_title
    if item.subsection_title:
        section = f"{section} / {item.subsection_title}"
    snippet = item.content
    if len(snippet) > MAX_SNIPPET_CHARS:
        snippet = snippet[: MAX_SNIPPET_CHARS - 3] + "..."
    return SearchKnowledgeHit(
        doc_id=item.doc_id,
        title=item.title,
        section=section,
        version=item.version,
        team=item.team,
        date=str(item.date),
        snippet=snippet,
    )