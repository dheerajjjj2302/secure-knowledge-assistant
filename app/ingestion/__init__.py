"""Document ingestion, metadata validation, and section-aware chunking."""

from app.ingestion.models import ChunkingConfig, DocumentChunk, IngestionResult
from app.ingestion.pipeline import ingest_documents

__all__ = [
    "ChunkingConfig",
    "DocumentChunk",
    "IngestionResult",
    "ingest_documents",
]