"""Top-level ingestion orchestration."""

from __future__ import annotations

from pathlib import Path

from app.ingestion.chunking import build_chunks
from app.ingestion.frontmatter import parse_metadata, split_frontmatter
from app.ingestion.models import (
    ChunkingConfig,
    IngestionError,
    IngestionResult,
    IngestionSummary,
    ParsedDocument,
    SkippedDocument,
    TeamCountSummary,
)
from app.ingestion.reader import discover_markdown_files, is_excluded_file, read_markdown_file
from app.ingestion.sections import parse_document_body
from app.ingestion.version_policy import apply_version_policy


def ingest_documents(
    source_directory: Path,
    *,
    chunking_config: ChunkingConfig | None = None,
) -> IngestionResult:
    """
  Parse, validate, and chunk Markdown knowledge-base documents.

  Only documents with ``status: current`` produce searchable chunks.
  """
    chunking_config = chunking_config or ChunkingConfig()
    root = source_directory.resolve()

    discovered = discover_markdown_files(root)
    parsed_documents: list[ParsedDocument] = []
    skipped: list[SkippedDocument] = []
    errors: list[IngestionError] = []

    excluded_skipped = 0

    for path in discovered:
        if is_excluded_file(path):
            excluded_skipped += 1
            skipped.append(
                SkippedDocument(
                    source_filename=path.name,
                    reason="excluded evaluation file",
                )
            )
            continue

        try:
            text = read_markdown_file(path, root)
            raw, body = split_frontmatter(text)
            metadata = parse_metadata(raw)
            heading, preamble, sections = parse_document_body(body)
            parsed_documents.append(
                ParsedDocument(
                    metadata=metadata,
                    source_filename=path.name,
                    document_heading=heading,
                    preamble=preamble,
                    sections=sections,
                )
            )
        except Exception as exc:  # noqa: BLE001 - convert to structured ingestion error
            errors.append(IngestionError(source_filename=path.name, message=str(exc)))

    searchable_documents, version_skipped, version_errors = apply_version_policy(parsed_documents)
    skipped.extend(version_skipped)
    errors.extend(version_errors)

    chunks = []
    for document in searchable_documents:
        chunks.extend(build_chunks(document, chunking_config))

    team_counts = TeamCountSummary()
    for document in searchable_documents:
        if document.metadata.team == "all":
            team_counts.all += 1
        elif document.metadata.team == "finance":
            team_counts.finance += 1
        elif document.metadata.team == "hr":
            team_counts.hr += 1

    summary = IngestionSummary(
        files_discovered=len(discovered),
        documents_processed=len(parsed_documents),
        searchable_documents=len(searchable_documents),
        superseded_skipped=len(version_skipped),
        excluded_skipped=excluded_skipped,
        validation_errors=len(errors),
        conflicts=len(version_errors),
        chunks_generated=len(chunks),
        team_counts=team_counts,
    )

    return IngestionResult(
        documents=searchable_documents,
        chunks=chunks,
        skipped=skipped,
        errors=errors,
        summary=summary,
    )