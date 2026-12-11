"""Connect Phase 4 ingestion, embeddings, and ChromaDB indexing."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.embeddings.service import EmbeddingService, get_embedding_service
from app.ingestion import ChunkingConfig, ingest_documents
from app.ingestion.models import DocumentChunk, IngestionResult, TeamCountSummary
from app.vectorstore.client import create_chroma_client
from app.vectorstore.repository import VectorStoreRepository


class IndexingFailure(BaseModel):
    stage: str
    message: str


class IndexingResult(BaseModel):
    documents_processed: int
    documents_skipped: int
    chunks_generated: int
    chunks_indexed: int
    embedding_model: str
    collection_name: str
    team_counts: TeamCountSummary
    ingestion: IngestionResult
    failures: list[IndexingFailure] = Field(default_factory=list)
    stale_chunks_removed: int = 0
    removed_documents: int = 0


def index_knowledge_base(
    source_directory: Path,
    *,
    settings: Settings | None = None,
    chunking_config: ChunkingConfig | None = None,
    embedding_service: EmbeddingService | None = None,
    repository: VectorStoreRepository | None = None,
) -> IndexingResult:
    settings = settings or get_settings()
    ingestion = ingest_documents(source_directory, chunking_config=chunking_config)

    failures = [
        IndexingFailure(stage="ingestion", message=f"{err.source_filename}: {err.message}")
        for err in ingestion.errors
    ]

    chunks = [chunk for chunk in ingestion.chunks if chunk.is_searchable]
    embedding_service = embedding_service or get_embedding_service(settings)
    repository = repository or VectorStoreRepository(
        create_chroma_client(settings),
        settings.chroma_collection,
    )

    vectors = _embed_chunks(chunks, embedding_service)
    chunks_indexed = 0
    stale_removed = 0

    try:
        chunks_indexed = repository.upsert_chunks(chunks, vectors)

        by_doc: dict[str, list[str]] = {}
        for chunk in chunks:
            by_doc.setdefault(chunk.doc_id, []).append(chunk.chunk_id)

        for doc_id, desired_ids in by_doc.items():
            existing_ids = set(repository.list_chunk_ids_for_doc(doc_id))
            stale_ids = sorted(existing_ids - set(desired_ids))
            stale_removed += repository.delete_chunk_ids(stale_ids)

        current_doc_ids = {chunk.doc_id for chunk in chunks}
        removed_documents = repository.remove_absent_documents(current_doc_ids)
    except Exception as exc:  # noqa: BLE001
        failures.append(IndexingFailure(stage="indexing", message=str(exc)))
        removed_documents = 0
        chunks_indexed = 0
        stale_removed = 0

    return IndexingResult(
        documents_processed=ingestion.summary.searchable_documents,
        documents_skipped=len(ingestion.skipped),
        chunks_generated=len(chunks),
        chunks_indexed=chunks_indexed,
        embedding_model=embedding_service.model_name,
        collection_name=repository.collection_name,
        team_counts=ingestion.summary.team_counts,
        ingestion=ingestion,
        failures=failures,
        stale_chunks_removed=stale_removed,
        removed_documents=removed_documents,
    )


def _embed_chunks(chunks: list[DocumentChunk], embedding_service: EmbeddingService) -> list[list[float]]:
    if not chunks:
        return []
    texts = [chunk.content for chunk in chunks]
    return embedding_service.embed_documents(texts)