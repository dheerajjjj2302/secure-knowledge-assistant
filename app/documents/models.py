"""Document access request and response models."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.auth.models import PrincipalTeam, DocumentTeam
from app.documents.constants import GENERIC_NOT_FOUND_MESSAGE, NOT_FOUND_STATUS_CODE, SUCCESS_STATUS_CODE


class DocumentMetadataView(BaseModel):
    doc_id: str
    title: str
    team: DocumentTeam
    version: str
    date: date
    source_filename: str


class SubsectionView(BaseModel):
    subsection_id: str
    subsection_title: str
    subsection_number: str | None = None


class SectionView(BaseModel):
    section_id: str
    section_title: str
    section_number: str | None = None
    content: str
    subsections: list[SubsectionView] = Field(default_factory=list)


class DocumentSectionResult(BaseModel):
    """Uniform envelope for section fetch (success and not-found)."""

    status_code: Literal[200, 404]
    message: str
    document: DocumentMetadataView | None = None
    section: SectionView | None = None

    @classmethod
    def not_found(cls) -> DocumentSectionResult:
        return cls(
            status_code=NOT_FOUND_STATUS_CODE,
            message=GENERIC_NOT_FOUND_MESSAGE,
            document=None,
            section=None,
        )

    @classmethod
    def success(
        cls,
        *,
        document: DocumentMetadataView,
        section: SectionView,
    ) -> DocumentSectionResult:
        return cls(
            status_code=SUCCESS_STATUS_CODE,
            message="",
            document=document,
            section=section,
        )


class SourceDocumentView(BaseModel):
    doc_id: str
    title: str
    team: DocumentTeam
    date: date
    version: str
    source_filename: str


class SourceListResult(BaseModel):
    principal_team: PrincipalTeam
    total: int
    sources: list[SourceDocumentView]


class SourceListDenied(BaseModel):
    """Returned when the principal cannot list sources."""

    principal_team: None = None
    total: int = 0
    sources: list[SourceDocumentView] = Field(default_factory=list)
    outcome: Literal["denied"] = "denied"
    message: str = "Access denied"