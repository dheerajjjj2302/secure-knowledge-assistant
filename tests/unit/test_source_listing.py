"""Source listing authorization tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.audit.logger import clear_audit_sink, set_audit_sink
from app.auth.models import Principal
from app.documents.catalog import KnowledgeCatalog, clear_knowledge_catalog_cache
from app.documents.sources import list_sources
from app.ingestion.models import EXCLUDED_KNOWLEDGE_FILENAMES
from tests.unit.test_document_access import _MemoryAuditSink


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DOCS = PROJECT_ROOT / "C2 Level _ Assessment" / "sample_docs"


@pytest.fixture
def catalog() -> KnowledgeCatalog:
    clear_knowledge_catalog_cache()
    return KnowledgeCatalog.load(SAMPLE_DOCS)


@pytest.fixture
def audit_sink() -> _MemoryAuditSink:
    clear_audit_sink()
    sink = _MemoryAuditSink()
    set_audit_sink(sink)
    return sink


def test_general_principal_sees_five_all_documents(catalog: KnowledgeCatalog) -> None:
    result = list_sources(Principal(team="general", key_id="g"), catalog=catalog)
    assert result.total == 5
    assert len(result.sources) == 5
    assert all(source.team == "all" for source in result.sources)


def test_finance_principal_sees_eight_documents(catalog: KnowledgeCatalog) -> None:
    result = list_sources(Principal(team="finance", key_id="f"), catalog=catalog)
    assert result.total == 8
    finance = [source for source in result.sources if source.team == "finance"]
    general = [source for source in result.sources if source.team == "all"]
    assert len(finance) == 3
    assert len(general) == 5


def test_hr_principal_sees_eight_documents(catalog: KnowledgeCatalog) -> None:
    result = list_sources(Principal(team="hr", key_id="h"), catalog=catalog)
    assert result.total == 8
    hr = [source for source in result.sources if source.team == "hr"]
    general = [source for source in result.sources if source.team == "all"]
    assert len(hr) == 3
    assert len(general) == 5


def test_hr_leave_policy_is_version_two_only(catalog: KnowledgeCatalog) -> None:
    result = list_sources(Principal(team="hr", key_id="h"), catalog=catalog)
    leave_entries = [source for source in result.sources if source.doc_id == "hr-leave-policy"]
    assert len(leave_entries) == 1
    assert leave_entries[0].version == "2.0"
    assert leave_entries[0].source_filename == "hr_leave_policy_v2.md"


def test_superseded_leave_v1_not_listed(catalog: KnowledgeCatalog) -> None:
    result = list_sources(Principal(team="hr", key_id="h"), catalog=catalog)
    filenames = {source.source_filename for source in result.sources}
    assert "hr_leave_policy_v1.md" not in filenames


def test_answer_key_never_listed(catalog: KnowledgeCatalog) -> None:
    for team in ("hr", "finance", "general"):
        result = list_sources(Principal(team=team, key_id=team), catalog=catalog)  # type: ignore[arg-type]
        filenames = {source.source_filename for source in result.sources}
        assert not filenames & EXCLUDED_KNOWLEDGE_FILENAMES


def test_general_list_never_shows_restricted_titles(catalog: KnowledgeCatalog) -> None:
    result = list_sources(Principal(team="general", key_id="g"), catalog=catalog)
    titles = {source.title.lower() for source in result.sources}
    assert "salary bands and compensation" not in titles
    assert all(source.team == "all" for source in result.sources)


def test_list_results_are_deterministic(catalog: KnowledgeCatalog) -> None:
    first = list_sources(Principal(team="finance", key_id="f"), catalog=catalog)
    second = list_sources(Principal(team="finance", key_id="f"), catalog=catalog)
    assert first.model_dump() == second.model_dump()


def test_invalid_principal_rejected(audit_sink: _MemoryAuditSink, catalog: KnowledgeCatalog) -> None:
    result = list_sources(Principal(team="guest", key_id="x"), catalog=catalog)  # type: ignore[arg-type]
    assert result.outcome == "denied"
    assert result.total == 0
    assert audit_sink.events[-1]["outcome"] == "denied"


def test_list_sources_audit_has_no_document_bodies(audit_sink: _MemoryAuditSink, catalog: KnowledgeCatalog) -> None:
    list_sources(Principal(team="hr", key_id="h"), catalog=catalog)
    serialized = str(audit_sink.events)
    assert "Annual Leave" not in serialized
    assert "hr_key" not in serialized
    assert audit_sink.events[-1]["tool"] == "list_sources"