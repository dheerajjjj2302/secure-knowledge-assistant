"""Pydantic models for ingestion inputs and outputs."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

DocumentTeam = Literal["hr", "finance", "all"]
SEARCHABLE_STATUS = "current"
EXCLUDED_KNOWLEDGE_FILENAMES = frozenset({"test_questions_all.md"})


class ChunkingConfig(BaseModel):
    """
    Token-oriented chunking settings.

    Token counts are **estimated** as ``ceil(word_count * tokens_per_word)``.
    ``granularity="subsection"`` is the production index (``###`` chunks).
    ``granularity="section"`` keeps each ``##`` chapter whole for the Part G comparison.
    """

    target_tokens: int = Field(default=450, ge=50)
    overlap_tokens: int = Field(default=50, ge=0)
    tokens_per_word: float = Field(default=1.33, gt=0)
    granularity: Literal["subsection", "section"] = "subsection"


class DocumentMetadata(BaseModel):
    title: str
    doc_id: str
    team: DocumentTeam
    date: date
    version: str
    status: str
    extras: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title", "doc_id", "version", "status")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value.strip()

    @property
    def is_searchable(self) -> bool:
        return self.status.strip().lower() == SEARCHABLE_STATUS


class ParsedDocument(BaseModel):
    metadata: DocumentMetadata
    source_filename: str
    document_heading: str | None = None
    preamble: str = ""
    sections: list[DocumentSection] = Field(default_factory=list)


class DocumentSection(BaseModel):
    section_title: str
    section_number: str | None = None
    content: str
    subsections: list[SubsectionInfo] = Field(default_factory=list)


class SubsectionInfo(BaseModel):
    subsection_title: str
    subsection_number: str | None = None


class DocumentChunk(BaseModel):
    chunk_id: str
    chunk_index: int
    doc_id: str
    title: str
    team: DocumentTeam
    date: date
    version: str
    status: str
    section_title: str
    subsection_title: str | None = None
    section_number: str | None = None
    subsection_number: str | None = None
    content: str
    source_filename: str
    is_searchable: bool = True


class SkippedDocument(BaseModel):
    source_filename: str
    reason: str
    doc_id: str | None = None


class IngestionError(BaseModel):
    source_filename: str
    message: str


class TeamCountSummary(BaseModel):
    all: int = 0
    finance: int = 0
    hr: int = 0


class IngestionSummary(BaseModel):
    files_discovered: int
    documents_processed: int
    searchable_documents: int
    superseded_skipped: int
    excluded_skipped: int
    validation_errors: int
    conflicts: int
    chunks_generated: int
    team_counts: TeamCountSummary


class IngestionResult(BaseModel):
    documents: list[ParsedDocument]
    chunks: list[DocumentChunk]
    skipped: list[SkippedDocument]
    errors: list[IngestionError]
    summary: IngestionSummary

    def to_json(self, indent: int | None = 2) -> str:
        return self.model_dump_json(indent=indent)