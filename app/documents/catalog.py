"""Searchable knowledge-base catalog from Phase 4 ingestion."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.config import Settings, get_settings
from app.ingestion.models import ChunkingConfig, ParsedDocument
from app.ingestion.pipeline import ingest_documents


class KnowledgeCatalog:
    """In-memory index of current searchable documents."""

    def __init__(self, documents: list[ParsedDocument]) -> None:
        self._documents = documents
        self._by_doc_id = {document.metadata.doc_id: document for document in documents}

    @classmethod
    def load(cls, source_directory: Path, *, settings: Settings | None = None) -> KnowledgeCatalog:
        settings = settings or get_settings()
        result = ingest_documents(
            source_directory,
            chunking_config=ChunkingConfig(
                target_tokens=settings.ingest_target_tokens,
                overlap_tokens=settings.ingest_overlap_tokens,
                tokens_per_word=settings.ingest_tokens_per_word,
            ),
        )
        return cls(result.documents)

    def get(self, doc_id: str) -> ParsedDocument | None:
        return self._by_doc_id.get(doc_id)

    def list_searchable_documents(self) -> list[ParsedDocument]:
        return list(self._documents)


def get_knowledge_catalog(settings: Settings | None = None) -> KnowledgeCatalog:
    settings = settings or get_settings()
    return _cached_catalog(settings.docs_path.resolve(), _catalog_settings_key(settings))


def clear_knowledge_catalog_cache() -> None:
    _cached_catalog.cache_clear()


def _catalog_settings_key(settings: Settings) -> tuple[int, int, float]:
    return (
        settings.ingest_target_tokens,
        settings.ingest_overlap_tokens,
        settings.ingest_tokens_per_word,
    )


@lru_cache
def _cached_catalog(docs_path: Path, _chunk_key: tuple[int, int, float]) -> KnowledgeCatalog:
    return KnowledgeCatalog.load(docs_path)