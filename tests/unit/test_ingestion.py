"""Document ingestion and chunking tests."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.ingestion import ChunkingConfig
from app.ingestion.frontmatter import parse_metadata, split_frontmatter
from app.ingestion.models import EXCLUDED_KNOWLEDGE_FILENAMES
from app.ingestion.pipeline import ingest_documents as ingest_documents_fn
from app.ingestion.sections import parse_document_body
from app.ingestion.version_policy import apply_version_policy
from app.ingestion.models import ParsedDocument, DocumentMetadata, DocumentSection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DOCS = PROJECT_ROOT / "C2 Level _ Assessment" / "sample_docs"
ANSWER_KEY = PROJECT_ROOT / "C2 Level _ Assessment" / "test_questions_all.md"


@pytest.fixture
def sample_docs_path() -> Path:
    return SAMPLE_DOCS


def test_valid_frontmatter_parsed(sample_docs_path: Path) -> None:
    text = (sample_docs_path / "hr_leave_policy_v2.md").read_text(encoding="utf-8")
    raw, body = split_frontmatter(text)
    metadata = parse_metadata(raw)

    assert metadata.title == "Leave Policy"
    assert metadata.doc_id == "hr-leave-policy"
    assert metadata.team == "hr"
    assert metadata.date == date(2026, 1, 15)
    assert metadata.version == "2.0"
    assert metadata.status == "current"
    assert body.startswith("# Leave Policy")


def test_missing_required_frontmatter_rejected() -> None:
    raw = {"title": "X", "doc_id": "x", "team": "all"}
    with pytest.raises(ValueError, match="Missing required frontmatter fields"):
        parse_metadata(raw)


def test_invalid_team_rejected() -> None:
    raw = {
        "title": "X",
        "doc_id": "x",
        "team": "admin",
        "date": "2026-01-01",
        "version": "1.0",
        "status": "current",
    }
    with pytest.raises(ValueError, match="Invalid team"):
        parse_metadata(raw)


def test_optional_metadata_preserved() -> None:
    text = (SAMPLE_DOCS / "hr_salary_bands.md").read_text(encoding="utf-8")
    metadata = parse_metadata(split_frontmatter(text)[0])
    assert metadata.extras.get("confidentiality") == "HR only"


def test_current_included_superseded_excluded(sample_docs_path: Path) -> None:
    result = ingest_documents_fn(sample_docs_path)
    filenames = {doc.source_filename for doc in result.documents}
    skipped = {item.source_filename for item in result.skipped}

    assert "hr_leave_policy_v2.md" in filenames
    assert "hr_leave_policy_v1.md" in skipped
    assert all(chunk.source_filename != "hr_leave_policy_v1.md" for chunk in result.chunks)


def test_leave_policy_v1_has_no_chunks(sample_docs_path: Path) -> None:
    result = ingest_documents_fn(sample_docs_path)
    assert not any(chunk.doc_id == "hr-leave-policy" and chunk.version == "1.0" for chunk in result.chunks)
    assert any(chunk.doc_id == "hr-leave-policy" and chunk.version == "2.0" for chunk in result.chunks)


def test_conflicting_current_versions_reported(tmp_path: Path) -> None:
    doc_a = ParsedDocument(
        metadata=DocumentMetadata(
            title="A",
            doc_id="dup-doc",
            team="all",
            date=date(2026, 1, 1),
            version="1.0",
            status="current",
        ),
        source_filename="a.md",
        sections=[DocumentSection(section_title="S", content="Body text.")],
    )
    doc_b = doc_a.model_copy(
        update={
            "source_filename": "b.md",
            "metadata": doc_a.metadata.model_copy(update={"version": "2.0"}),
        }
    )
    searchable, skipped, errors = apply_version_policy([doc_a, doc_b])
    assert not searchable
    assert errors
    assert "Conflicting current versions" in errors[0].message


def test_section_headings_extracted() -> None:
    body = "# Title\n\nIntro text\n\n## Section A\n\nPara\n\n### Sub 1\n\nDetail\n\n## Section B\n\nMore"
    heading, preamble, sections = parse_document_body(body)
    assert heading == "Title"
    assert preamble == "Intro text"
    assert len(sections) == 2
    assert sections[0].section_title == "Section A"
    assert sections[0].subsections[0].subsection_title == "Sub 1"
    assert "### Sub 1" in sections[0].content


def test_table_preserved_in_section_content() -> None:
    body = "## Data\n\n| Col | Val |\n| --- | --- |\n| A | 1 |\n"
    _, _, sections = parse_document_body(body)
    assert "| Col | Val |" in sections[0].content


def test_empty_section_handled() -> None:
    body = "## Empty\n\n## Filled\n\nContent"
    _, _, sections = parse_document_body(body)
    assert sections[0].section_title == "Empty"
    assert sections[0].content == ""
    assert sections[1].content == "Content"


def test_chunk_metadata_and_deterministic_ids(sample_docs_path: Path) -> None:
    first = ingest_documents_fn(sample_docs_path)
    second = ingest_documents_fn(sample_docs_path)
    assert [c.chunk_id for c in first.chunks] == [c.chunk_id for c in second.chunks]
    assert [c.content for c in first.chunks] == [c.content for c in second.chunks]
    sample = first.chunks[0]
    assert sample.doc_id
    assert sample.title
    assert sample.team in {"hr", "finance", "all"}
    assert sample.section_title


def test_split_chunks_retain_section_and_subsection_headings(sample_docs_path: Path) -> None:
    result = ingest_documents_fn(sample_docs_path)
    split_chunks = [
        chunk
        for chunk in result.chunks
        if chunk.source_filename == "employee_handbook.md" and chunk.chunk_index > 0
    ]
    assert split_chunks
    for chunk in split_chunks:
        assert f"## {chunk.section_title}" in chunk.content
        if chunk.subsection_title:
            assert chunk.subsection_title in chunk.content


def test_dataset_inventory_counts(sample_docs_path: Path) -> None:
    result = ingest_documents_fn(sample_docs_path)
    assert result.summary.files_discovered == 12
    assert result.summary.searchable_documents == 11
    assert result.summary.superseded_skipped == 1
    assert result.summary.team_counts.all == 5
    assert result.summary.team_counts.finance == 3
    assert result.summary.team_counts.hr == 3


def test_answer_key_never_ingested(tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "valid.md").write_text(
        "---\ntitle: T\ndoc_id: t\nteam: all\ndate: 2026-01-01\nversion: 1.0\nstatus: current\n---\n\n## S\n\nX\n",
        encoding="utf-8",
    )
    (docs_dir / "test_questions_all.md").write_text("# answer key\n", encoding="utf-8")
    result = ingest_documents_fn(docs_dir)
    assert result.summary.searchable_documents == 1
    assert any(s.source_filename == "test_questions_all.md" for s in result.skipped)
    assert EXCLUDED_KNOWLEDGE_FILENAMES == {"test_questions_all.md"}


def test_answer_key_not_in_default_sample_dir(sample_docs_path: Path) -> None:
    assert not (sample_docs_path / "test_questions_all.md").exists()
    assert ANSWER_KEY.exists()


def test_section_granularity_keeps_handbook_chapters_whole(sample_docs_path: Path) -> None:
    chapters = ingest_documents_fn(
        sample_docs_path,
        chunking_config=ChunkingConfig(granularity="section"),
    )
    handbook = [chunk for chunk in chapters.chunks if chunk.source_filename == "employee_handbook.md"]
    assert handbook
    assert all(chunk.subsection_title is None for chunk in handbook)
    subsections = ingest_documents_fn(sample_docs_path)
    subsection_chunks = [
        chunk for chunk in subsections.chunks if chunk.source_filename == "employee_handbook.md"
    ]
    assert len(subsection_chunks) > len(handbook)


def test_handbook_has_numbered_sections_and_subsections(sample_docs_path: Path) -> None:
    result = ingest_documents_fn(sample_docs_path)
    handbook = next(doc for doc in result.documents if doc.source_filename == "employee_handbook.md")
    assert any(section.section_number == "1" for section in handbook.sections)
    assert any(section.subsections for section in handbook.sections)
    handbook_chunks = [c for c in result.chunks if c.source_filename == "employee_handbook.md"]
    assert any(c.subsection_number for c in handbook_chunks)


def test_handbook_subsections_are_not_merged(sample_docs_path: Path) -> None:
    result = ingest_documents_fn(sample_docs_path)
    titles = [
        chunk.subsection_title
        for chunk in result.chunks
        if chunk.source_filename == "employee_handbook.md" and chunk.subsection_title
    ]
    assert any(title.startswith("5.3 ") for title in titles)
    assert any(title.startswith("5.4 ") for title in titles)


def test_ingestion_json_serialization(sample_docs_path: Path) -> None:
    result = ingest_documents_fn(sample_docs_path)
    parsed = json.loads(result.to_json())
    assert "chunks" in parsed
    assert parsed["summary"]["chunks_generated"] == len(result.chunks)


def test_team_metadata_not_inferred_from_filename(tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "looks_like_hr.md").write_text(
        "---\ntitle: T\ndoc_id: all-doc\nteam: all\ndate: 2026-01-01\nversion: 1.0\nstatus: current\n---\n\n## S\n\nX\n",
        encoding="utf-8",
    )
    result = ingest_documents_fn(docs_dir)
    assert result.documents[0].metadata.team == "all"


def test_large_section_split_and_overlap(tmp_path: Path) -> None:
    paragraph = "Word " * 120
    doc = tmp_path / "big.md"
    doc.write_text(
        "---\ntitle: Big\ndoc_id: big\nteam: all\ndate: 2026-01-01\nversion: 1.0\nstatus: current\n---\n\n"
        f"## Big\n\n{paragraph}\n\n{paragraph}\n\n{paragraph}\n",
        encoding="utf-8",
    )
    result = ingest_documents_fn(tmp_path, chunking_config=ChunkingConfig(target_tokens=80, overlap_tokens=20))
    assert len(result.chunks) > 1
    assert all(chunk.content.strip() for chunk in result.chunks)