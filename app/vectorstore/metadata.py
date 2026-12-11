"""Convert ingestion chunks to Chroma-compatible metadata."""

from __future__ import annotations

from typing import Any

from app.ingestion.models import DocumentChunk


def chunk_to_chroma_metadata(chunk: DocumentChunk) -> dict[str, Any]:
    """Return scalar metadata values supported by ChromaDB."""
    return {
        "doc_id": chunk.doc_id,
        "title": chunk.title,
        "team": chunk.team,
        "date": chunk.date.isoformat(),
        "version": chunk.version,
        "status": chunk.status,
        "section_title": chunk.section_title,
        "subsection_title": chunk.subsection_title or "",
        "chunk_index": int(chunk.chunk_index),
        "source_filename": chunk.source_filename,
    }