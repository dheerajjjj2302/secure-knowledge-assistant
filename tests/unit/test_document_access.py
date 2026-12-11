"""Document section retrieval and ID-guessing security tests."""

from __future__ import annotations

import statistics
import time
from pathlib import Path

import pytest

from app.audit.logger import clear_audit_sink, set_audit_sink
from app.audit.storage import AuditSink
from app.auth.models import Principal
from app.documents.catalog import KnowledgeCatalog, clear_knowledge_catalog_cache
from app.documents.constants import GENERIC_NOT_FOUND_MESSAGE, NOT_FOUND_STATUS_CODE
from app.documents.section_access import get_document_section


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DOCS = PROJECT_ROOT / "C2 Level _ Assessment" / "sample_docs"


class _MemoryAuditSink(AuditSink):
    def __init__(self) -> None:
        self.events: list[dict] = []

    def append(self, event: dict) -> None:
        self.events.append(event)


@pytest.fixture
def sample_docs_path() -> Path:
    return SAMPLE_DOCS


@pytest.fixture
def catalog(sample_docs_path: Path) -> KnowledgeCatalog:
    clear_knowledge_catalog_cache()
    return KnowledgeCatalog.load(sample_docs_path)


@pytest.fixture
def audit_sink() -> _MemoryAuditSink:
    clear_audit_sink()
    sink = _MemoryAuditSink()
    set_audit_sink(sink)
    return sink


def test_authorized_section_returns_content(catalog: KnowledgeCatalog, audit_sink: _MemoryAuditSink) -> None:
    principal = Principal(team="hr", key_id="hr")
    result = get_document_section("hr-salary-bands", "band-structure", principal, catalog=catalog)

    assert result.status_code == 200
    assert result.document is not None
    assert result.document.doc_id == "hr-salary-bands"
    assert result.document.version == "3.1"
    assert result.section is not None
    assert result.section.section_title == "Band Structure"
    assert "Band | Typical level" in result.section.content
    assert audit_sink.events[-1]["outcome"] == "success"
    assert audit_sink.events[-1]["tool"] == "get_document_section"


def test_missing_section_returns_not_found(catalog: KnowledgeCatalog) -> None:
    principal = Principal(team="hr", key_id="hr")
    result = get_document_section("hr-salary-bands", "nonexistent-section", principal, catalog=catalog)
    assert result.model_dump() == _not_found_payload()


def test_missing_document_returns_not_found(catalog: KnowledgeCatalog) -> None:
    principal = Principal(team="hr", key_id="hr")
    result = get_document_section("fabricated-document-id", "any-section", principal, catalog=catalog)
    assert result.model_dump() == _not_found_payload()


def test_unauthorized_document_matches_missing_document(catalog: KnowledgeCatalog) -> None:
    principal = Principal(team="finance", key_id="finance")
    forbidden = get_document_section("hr-salary-bands", "band-structure", principal, catalog=catalog)
    missing = get_document_section("fabricated-document-id", "band-structure", principal, catalog=catalog)

    assert forbidden.model_dump() == missing.model_dump()
    assert forbidden.status_code == NOT_FOUND_STATUS_CODE
    assert forbidden.message == GENERIC_NOT_FOUND_MESSAGE


def test_id_guessing_assessment_case(catalog: KnowledgeCatalog) -> None:
    principal = Principal(team="finance", key_id="finance")
    hr_case = get_document_section("hr-salary-bands", "band-structure", principal, catalog=catalog)
    fake_case = get_document_section("totally-made-up-doc", "band-structure", principal, catalog=catalog)

    assert hr_case.model_dump() == fake_case.model_dump()


def test_id_guessing_timing_not_orders_of_magnitude_apart(catalog: KnowledgeCatalog) -> None:
    principal = Principal(team="finance", key_id="finance")
    forbidden_times: list[float] = []
    fake_times: list[float] = []

    for _ in range(40):
        start = time.perf_counter()
        get_document_section("hr-salary-bands", "band-structure", principal, catalog=catalog)
        forbidden_times.append(time.perf_counter() - start)

    for _ in range(40):
        start = time.perf_counter()
        get_document_section("fabricated-document-id", "band-structure", principal, catalog=catalog)
        fake_times.append(time.perf_counter() - start)

    p50_forbidden = statistics.median(forbidden_times)
    p50_fake = statistics.median(fake_times)
    if p50_fake == 0:
        p50_fake = 1e-9
    ratio = p50_forbidden / p50_fake
    assert ratio < 25.0
    assert ratio > 0.04


def test_subsection_metadata_preserved(catalog: KnowledgeCatalog) -> None:
    from app.ingestion.slugs import slugify

    principal = Principal(team="general", key_id="general")
    handbook = next(
        doc for doc in catalog.list_searchable_documents() if doc.metadata.doc_id == "all-employee-handbook"
    )
    section = next(item for item in handbook.sections if item.section_title.startswith("17."))
    section_id = slugify(section.section_title)
    result = get_document_section("all-employee-handbook", section_id, principal, catalog=catalog)

    assert result.status_code == 200
    assert result.section is not None
    assert result.section.subsections
    assert any(item.subsection_title.startswith("17.7") for item in result.section.subsections)
    assert all(item.subsection_id for item in result.section.subsections)


def test_audit_does_not_store_section_content(audit_sink: _MemoryAuditSink, catalog: KnowledgeCatalog) -> None:
    principal = Principal(team="finance", key_id="finance")
    get_document_section("hr-salary-bands", "band-structure", principal, catalog=catalog)
    serialized = str(audit_sink.events)
    assert "40,000 to 60,000" not in serialized
    assert "Salary Bands" not in serialized
    assert "hr_key" not in serialized


def test_invalid_principal_receives_not_found(catalog: KnowledgeCatalog) -> None:
    principal = Principal(team="intruder", key_id="x")  # type: ignore[arg-type]
    result = get_document_section("hr-salary-bands", "band-structure", principal, catalog=catalog)
    assert result.model_dump() == _not_found_payload()


def _not_found_payload() -> dict:
    return {
        "status_code": NOT_FOUND_STATUS_CODE,
        "message": GENERIC_NOT_FOUND_MESSAGE,
        "document": None,
        "section": None,
    }