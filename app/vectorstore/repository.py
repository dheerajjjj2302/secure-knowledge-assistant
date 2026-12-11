"""ChromaDB repository for knowledge chunks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from chromadb.api import ClientAPI
from chromadb.api.models.Collection import Collection

from app.ingestion.models import DocumentChunk
from app.vectorstore.metadata import chunk_to_chroma_metadata


@dataclass(frozen=True, slots=True)
class CollectionStatistics:
    name: str
    count: int


class VectorStoreRepository:
    """Persist and manage chunk vectors in ChromaDB via HTTP."""

    def __init__(self, client: ClientAPI, collection_name: str) -> None:
        self._client = client
        self._collection_name = collection_name
        self._collection: Collection | None = None

    @property
    def collection_name(self) -> str:
        return self._collection_name

    def get_or_create_collection(self) -> Collection:
        if self._collection is None:
            self._collection = self._client.get_or_create_collection(
                name=self._collection_name,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection

    def upsert_chunks(self, chunks: list[DocumentChunk], embeddings: list[list[float]]) -> int:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings length mismatch")
        if not chunks:
            return 0

        collection = self.get_or_create_collection()
        collection.upsert(
            ids=[chunk.chunk_id for chunk in chunks],
            documents=[chunk.content for chunk in chunks],
            embeddings=embeddings,
            metadatas=[chunk_to_chroma_metadata(chunk) for chunk in chunks],
        )
        return len(chunks)

    def delete_chunk_ids(self, chunk_ids: list[str]) -> int:
        if not chunk_ids:
            return 0
        collection = self.get_or_create_collection()
        collection.delete(ids=chunk_ids)
        return len(chunk_ids)

    def list_chunk_ids_for_doc(self, doc_id: str) -> list[str]:
        collection = self.get_or_create_collection()
        result = collection.get(where={"doc_id": doc_id}, include=[])
        return list(result.get("ids") or [])

    def get_chunks_by_ids(self, chunk_ids: list[str]) -> dict[str, Any]:
        if not chunk_ids:
            return {"ids": [], "documents": [], "metadatas": []}
        collection = self.get_or_create_collection()
        return collection.get(ids=chunk_ids, include=["documents", "metadatas"])

    def query_with_filters(
        self,
        *,
        where: dict[str, Any] | None = None,
        include: list[str] | None = None,
    ) -> dict[str, Any]:
        """Internal filter helper for tests and future authorized retrieval."""
        collection = self.get_or_create_collection()
        return collection.get(where=where, include=include or ["metadatas", "documents"])

    def similarity_search(
        self,
        *,
        query_embedding: list[float],
        n_results: int,
        where: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Run vector similarity search with a mandatory metadata filter.

        Callers must supply an authorization filter; unrestricted search is not supported.
        """
        if not where:
            raise ValueError("similarity_search requires a metadata where clause")
        collection = self.get_or_create_collection()
        return collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where,
            include=["documents", "metadatas", "distances"],
        )

    def list_distinct_doc_ids(self) -> set[str]:
        collection = self.get_or_create_collection()
        result = collection.get(include=["metadatas"])
        metadatas = result.get("metadatas") or []
        return {metadata["doc_id"] for metadata in metadatas if metadata and "doc_id" in metadata}

    def replace_document_chunks(
        self,
        doc_id: str,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
    ) -> tuple[int, int]:
        """
        Upsert current chunks for ``doc_id``, then remove stale IDs for that document only.
        """
        doc_pairs = [(chunk, vector) for chunk, vector in zip(chunks, embeddings, strict=True) if chunk.doc_id == doc_id]
        doc_chunks = [chunk for chunk, _ in doc_pairs]
        doc_embeddings = [vector for _, vector in doc_pairs]
        upserted = self.upsert_chunks(doc_chunks, doc_embeddings)

        desired_ids = {chunk.chunk_id for chunk in doc_chunks}
        existing_ids = set(self.list_chunk_ids_for_doc(doc_id))
        stale_ids = sorted(existing_ids - desired_ids)
        deleted = self.delete_chunk_ids(stale_ids)
        return upserted, deleted

    def statistics(self) -> CollectionStatistics:
        collection = self.get_or_create_collection()
        return CollectionStatistics(name=self._collection_name, count=collection.count())

    def remove_absent_documents(self, current_doc_ids: set[str]) -> int:
        removed = 0
        for doc_id in self.list_distinct_doc_ids():
            if doc_id not in current_doc_ids:
                removed += self.delete_chunk_ids(self.list_chunk_ids_for_doc(doc_id))
        return removed