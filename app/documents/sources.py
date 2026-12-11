"""Authorized document catalog listing."""

from __future__ import annotations

from app.audit.logger import record_audit_event
from app.auth.authorization import can_access, is_valid_principal_team
from app.auth.models import Principal
from app.config import Settings, get_settings
from app.documents.catalog import KnowledgeCatalog, get_knowledge_catalog
from app.documents.constants import AUDIT_TOOL_LIST_SOURCES
from app.documents.models import SourceDocumentView, SourceListDenied, SourceListResult
from app.ingestion.models import ParsedDocument


def list_sources(
    principal: Principal,
    *,
    catalog: KnowledgeCatalog | None = None,
    settings: Settings | None = None,
    record_audit: bool = True,
) -> SourceListResult | SourceListDenied:
    """List current documents visible to the authenticated principal."""
    settings = settings or get_settings()
    catalog = catalog or get_knowledge_catalog(settings)

    if not is_valid_principal_team(principal.team):
        if record_audit:
            record_audit_event(None, AUDIT_TOOL_LIST_SOURCES, None, "denied")
        return SourceListDenied()

    visible = [
        _source_view(document)
        for document in catalog.list_searchable_documents()
        if document.metadata.is_searchable and can_access(principal.team, document.metadata.team)
    ]
    visible.sort(key=lambda item: (item.team, item.title.lower(), item.doc_id))

    if record_audit:
        record_audit_event(principal.team, AUDIT_TOOL_LIST_SOURCES, None, "success")
    return SourceListResult(
        principal_team=principal.team,
        total=len(visible),
        sources=visible,
    )


def _source_view(document: ParsedDocument) -> SourceDocumentView:
    metadata = document.metadata
    return SourceDocumentView(
        doc_id=metadata.doc_id,
        title=metadata.title,
        team=metadata.team,
        date=metadata.date,
        version=metadata.version,
        source_filename=document.source_filename,
    )