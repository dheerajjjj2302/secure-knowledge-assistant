"""Grounded answer response models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Citation(BaseModel):
    doc_id: str
    document_title: str
    version: str
    section_title: str
    subsection_title: str | None = None
    source_filename: str
    chunk_id: str

    def format_label(self) -> str:
        section = self.subsection_title or self.section_title
        base = f"[{self.document_title}, Section {section}]"
        if self.version:
            return f"{base} (v{self.version})"
        return base


class AnswerResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    abstained: bool
    evidence_count: int


class ModelAnswerPayload(BaseModel):
    """Structured JSON shape requested from the LLM."""

    abstain: bool
    answer: str
    cited_chunk_ids: list[str] = Field(default_factory=list)