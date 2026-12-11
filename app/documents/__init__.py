"""Document-level access (sections and catalog listing)."""

from app.documents.constants import GENERIC_NOT_FOUND_MESSAGE
from app.documents.models import DocumentSectionResult, SourceListResult
from app.documents.section_access import get_document_section
from app.documents.sources import list_sources

__all__ = [
    "GENERIC_NOT_FOUND_MESSAGE",
    "DocumentSectionResult",
    "SourceListResult",
    "get_document_section",
    "list_sources",
]