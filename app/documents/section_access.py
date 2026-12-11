"""Authorized document section retrieval."""

from __future__ import annotations

import logging

from app.audit.logger import record_audit_event
from app.auth.authorization import can_access, is_valid_principal_team
from app.auth.models import Principal
from app.config import Settings, get_settings
from app.documents.catalog import KnowledgeCatalog, get_knowledge_catalog
from app.documents.constants import AUDIT_TOOL_GET_SECTION
from app.documents.models import (
    DocumentMetadataView,
    DocumentSectionResult,
    SectionView,
    SubsectionView,
)
from app.ingestion.models import DocumentSection, ParsedDocument
from app.ingestion.slugs import is_valid_identifier, slugify

_logger = logging.getLogger(__name__)


def get_document_section(
    doc_id: str,
    section_id: str,
    principal: Principal,
    *,
    catalog: KnowledgeCatalog | None = None,
    settings: Settings | None = None,
    record_audit: bool = True,
) -> DocumentSectionResult:
    """
    Fetch one section from the knowledge catalog for an authenticated principal.

    Callers must supply the Phase 2 principal; team is never taken from other inputs.
    """
    settings = settings or get_settings()
    catalog = catalog or get_knowledge_catalog(settings)

    audit_query = _audit_section_query(doc_id, section_id)

    if not is_valid_principal_team(principal.team):
        if record_audit:
            record_audit_event(None, AUDIT_TOOL_GET_SECTION, audit_query, "denied")
        return DocumentSectionResult.not_found()

    normalized_doc_id = doc_id.strip()
    normalized_section_id = section_id.strip()

    if not is_valid_identifier(normalized_doc_id) or not is_valid_identifier(normalized_section_id):
        if record_audit:
            record_audit_event(principal.team, AUDIT_TOOL_GET_SECTION, audit_query, "not_found")
        return DocumentSectionResult.not_found()

    document = catalog.get(normalized_doc_id)
    if document is None:
        if record_audit:
            record_audit_event(principal.team, AUDIT_TOOL_GET_SECTION, audit_query, "not_found")
        return DocumentSectionResult.not_found()

    if not _principal_may_read_document(principal.team, document):
        if record_audit:
            record_audit_event(principal.team, AUDIT_TOOL_GET_SECTION, audit_query, "denied")
        return DocumentSectionResult.not_found()

    section = _find_section(document, normalized_section_id)
    if section is None:
        if record_audit:
            record_audit_event(principal.team, AUDIT_TOOL_GET_SECTION, audit_query, "not_found")
        return DocumentSectionResult.not_found()

    result = DocumentSectionResult.success(
        document=_document_metadata_view(document),
        section=_section_view(section, normalized_section_id),
    )
    if record_audit:
        record_audit_event(principal.team, AUDIT_TOOL_GET_SECTION, audit_query, "success")
    return result


def _principal_may_read_document(principal_team: str, document: ParsedDocument) -> bool:
    if not document.metadata.is_searchable:
        return False
    return can_access(principal_team, document.metadata.team)


def _find_section(document: ParsedDocument, section_id: str) -> DocumentSection | None:
    for section in document.sections:
        if slugify(section.section_title) == section_id:
            return section
    return None


def _document_metadata_view(document: ParsedDocument) -> DocumentMetadataView:
    metadata = document.metadata
    return DocumentMetadataView(
        doc_id=metadata.doc_id,
        title=metadata.title,
        team=metadata.team,
        version=metadata.version,
        date=metadata.date,
        source_filename=document.source_filename,
    )


def _section_view(section: DocumentSection, section_id: str) -> SectionView:
    return SectionView(
        section_id=section_id,
        section_title=section.section_title,
        section_number=section.section_number,
        content=section.content,
        subsections=[
            SubsectionView(
                subsection_id=slugify(item.subsection_title),
                subsection_title=item.subsection_title,
                subsection_number=item.subsection_number,
            )
            for item in section.subsections
        ],
    )


def _audit_section_query(doc_id: str, section_id: str) -> str:
    return f"doc_id={doc_id.strip()};section_id={section_id.strip()}"