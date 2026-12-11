"""Retrieval result and evidence models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

SearchOutcome = Literal["success", "not_found", "error", "denied"]


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    """One snippet with citation metadata for downstream answer generation."""

    chunk_id: str
    doc_id: str
    title: str
    source_filename: str
    version: str
    team: str
    date: str
    section_title: str
    subsection_title: str | None
    chunk_index: int
    content: str
    vector_distance: float | None
    rerank_score: float | None


@dataclass(frozen=True, slots=True)
class SearchKnowledgeResult:
    """Structured output of ``search_knowledge``."""

    query: str
    evidence: tuple[EvidenceItem, ...]
    outcome: SearchOutcome
    embedding_model: str
    collection_name: str
    candidate_count: int
    reranker_enabled: bool
    reranker_model: str | None = None
    failures: tuple[str, ...] = field(default_factory=tuple)