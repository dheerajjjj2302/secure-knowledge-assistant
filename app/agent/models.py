"""Agent run result models."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.agent.state import AgentIntent
from app.documents.models import DocumentSectionResult, SourceListDenied, SourceListResult
from app.llm.models import Citation


class AgentRunResult(BaseModel):
    original_query: str
    intent: AgentIntent
    answer: str = ""
    citations: list[Citation] = Field(default_factory=list)
    abstained: bool = True
    rewrite_count: int = 0
    rewritten_query: str | None = None
    source_list: SourceListResult | SourceListDenied | None = None
    document_section: DocumentSectionResult | None = None
    error: str | None = None