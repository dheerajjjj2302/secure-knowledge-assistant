"""Vector repository tests with a fake Chroma collection."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from app.ingestion.models import DocumentChunk
from app.vectorstore.repository import VectorStoreRepository


class FakeCollection:
    def __init__(self, name: str) -> None:
        self.name = name
        self.metadata = {"hnsw:space": "cosine"}
        self._rows: dict[str, dict[str, Any]] = {}

    def upsert(
        self,
        *,
        ids: list[str],
        documents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict[str, Any]],
    ) -> None:
        for row_id, document, embedding, metadata in zip(ids, documents, embeddings, metadatas, strict=True):
            self._rows[row_id] = {
                "document": document,
                "embedding": embedding,
                "metadata": metadata,
            }

    def get(
        self,
        ids: list[str] | None = None,
        where: dict[str, Any] | None = None,
        include: list[str] | None = None,
    ) -> dict[str, Any]:
        if ids is None:
            selected = [
                row_id
                for row_id, row in self._rows.items()
                if not where or _matches(where, row["metadata"])
            ]
        else:
            selected = [
                row_id
                for row_id in ids
                if row_id in self._rows and (not where or _matches(where, self._rows[row_id]["metadata"]))
            ]

        documents = [self._rows[row_id]["document"] for row_id in selected]
        metadatas = [self._rows[row_id]["metadata"] for row_id in selected]
        payload: dict[str, Any] = {"ids": selected}
        if include is not None:
            if "documents" in include:
                payload["documents"] = documents
            if "metadatas" in include:
                payload["metadatas"] = metadatas
        return payload

    def delete(self, ids: list[str] | None = None) -> None:
        for row_id in ids or []:
            self._rows.pop(row_id, None)

    def count(self) -> int:
        return len(self._rows)


class FakeClient:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def get_or_create_collection(self, name: str, metadata: dict[str, Any] | None = None) -> FakeCollection:
        return self.collections.setdefault(name, FakeCollection(name))


def _matches(where: dict[str, Any], metadata: dict[str, Any]) -> bool:
    return all(metadata.get(key) == value for key, value in where.items())


def _chunk(chunk_id: str, doc_id: str, *, version: str = "1.0", team: str = "all", content: str = "body") -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        chunk_index=0,
        doc_id=doc_id,
        title="Title",
        team=team,  # type: ignore[arg-type]
        date=date(2026, 1, 1),
        version=version,
        status="current",
        section_title="Section",
        content=content,
        source_filename="file.md",
    )


def test_collection_created_and_stats() -> None:
    repo = VectorStoreRepository(FakeClient(), "test_collection")  # type: ignore[arg-type]
    stats = repo.statistics()
    assert stats.name == "test_collection"
    assert stats.count == 0


def test_upsert_stores_metadata() -> None:
    repo = VectorStoreRepository(FakeClient(), "docs")  # type: ignore[arg-type]
    chunk = _chunk("doc::sec::0000", "doc")
    repo.upsert_chunks([chunk], [[1.0, 2.0, 3.0]])
    result = repo.get_chunks_by_ids(["doc::sec::0000"])
    assert result["documents"][0] == "body"
    metadata = result["metadatas"][0]
    assert metadata["doc_id"] == "doc"
    assert metadata["team"] == "all"
    assert metadata["version"] == "1.0"
    assert metadata["section_title"] == "Section"


def test_upsert_updates_existing_id_without_duplicate() -> None:
    repo = VectorStoreRepository(FakeClient(), "docs")  # type: ignore[arg-type]
    chunk_v1 = _chunk("doc::sec::0000", "doc", content="old")
    chunk_v2 = _chunk("doc::sec::0000", "doc", content="new")
    repo.upsert_chunks([chunk_v1], [[1.0]])
    repo.upsert_chunks([chunk_v2], [[2.0]])
    stored = repo.get_chunks_by_ids(["doc::sec::0000"])
    assert stored["documents"] == ["new"]
    assert repo.statistics().count == 1


def test_metadata_filter_works() -> None:
    repo = VectorStoreRepository(FakeClient(), "docs")  # type: ignore[arg-type]
    repo.upsert_chunks(
        [
            _chunk("hr::a::0000", "hr-doc", team="hr"),
            _chunk("all::a::0000", "all-doc", team="all"),
        ],
        [[1.0], [2.0]],
    )
    filtered = repo.query_with_filters(where={"team": "hr"})
    assert filtered["ids"] == ["hr::a::0000"]


def test_replace_document_chunks_removes_stale_only_for_that_doc() -> None:
    repo = VectorStoreRepository(FakeClient(), "docs")  # type: ignore[arg-type]
    repo.upsert_chunks(
        [
            _chunk("doc-a::s::0000", "doc-a"),
            _chunk("doc-a::s::0001", "doc-a"),
            _chunk("doc-b::s::0000", "doc-b"),
        ],
        [[1.0], [2.0], [3.0]],
    )
    updated = [_chunk("doc-a::s::0000", "doc-a", content="updated")]
    repo.replace_document_chunks("doc-a", updated, [[9.0]])
    assert repo.statistics().count == 2
    assert repo.list_chunk_ids_for_doc("doc-a") == ["doc-a::s::0000"]
    assert repo.list_chunk_ids_for_doc("doc-b") == ["doc-b::s::0000"]