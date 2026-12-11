"""Backward-compatible alias for the ingestion package (Phase 4)."""

from app.ingestion import ChunkingConfig, DocumentChunk, IngestionResult, ingest_documents

__all__ = [
    "ChunkingConfig",
    "DocumentChunk",
    "IngestionResult",
    "ingest_documents",
]