"""Searchable document selection and version conflict detection."""

from __future__ import annotations

from collections import defaultdict

from app.ingestion.models import IngestionError, ParsedDocument, SkippedDocument


def apply_version_policy(
    documents: list[ParsedDocument],
) -> tuple[list[ParsedDocument], list[SkippedDocument], list[IngestionError]]:
    searchable: list[ParsedDocument] = []
    skipped: list[SkippedDocument] = []
    errors: list[IngestionError] = []
    current_by_doc_id: dict[str, list[ParsedDocument]] = defaultdict(list)

    for document in documents:
        metadata = document.metadata
        if metadata.is_searchable:
            current_by_doc_id[metadata.doc_id].append(document)
        else:
            skipped.append(
                SkippedDocument(
                    source_filename=document.source_filename,
                    reason=f"non-searchable status: {metadata.status}",
                    doc_id=metadata.doc_id,
                )
            )

    for doc_id, docs in current_by_doc_id.items():
        if len(docs) > 1:
            filenames = ", ".join(doc.source_filename for doc in docs)
            errors.append(
                IngestionError(
                    source_filename=filenames,
                    message=(
                        f"Conflicting current versions for doc_id {doc_id!r}: "
                        f"{len(docs)} files marked status 'current'"
                    ),
                )
            )
            continue
        searchable.append(docs[0])

    return searchable, skipped, errors