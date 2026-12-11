"""Fake Chroma client/collection for unit tests."""

from __future__ import annotations

import math
from typing import Any


def matches_chroma_where(where: dict[str, Any], metadata: dict[str, Any]) -> bool:
    if "$and" in where:
        return all(matches_chroma_where(clause, metadata) for clause in where["$and"])

    for key, expected in where.items():
        actual = metadata.get(key)
        if isinstance(expected, dict):
            if "$eq" in expected:
                if actual != expected["$eq"]:
                    return False
            elif "$in" in expected:
                if actual not in expected["$in"]:
                    return False
            else:
                return False
        elif actual != expected:
            return False
    return True


def _cosine_distance(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 1.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 1.0
    similarity = dot / (na * nb)
    return 1.0 - similarity


class FakeCollection:
    def __init__(self, name: str) -> None:
        self.name = name
        self.metadata = {"hnsw:space": "cosine"}
        self._rows: dict[str, dict[str, Any]] = {}
        self.last_query_where: dict[str, Any] | None = None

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
                if not where or matches_chroma_where(where, row["metadata"])
            ]
        else:
            selected = [
                row_id
                for row_id in ids
                if row_id in self._rows and (not where or matches_chroma_where(where, self._rows[row_id]["metadata"]))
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

    def query(
        self,
        query_embeddings: list[list[float]],
        n_results: int,
        where: dict[str, Any] | None = None,
        include: list[str] | None = None,
    ) -> dict[str, Any]:
        self.last_query_where = where
        query_vector = query_embeddings[0]
        scored: list[tuple[float, str]] = []
        for row_id, row in self._rows.items():
            if where and not matches_chroma_where(where, row["metadata"]):
                continue
            distance = _cosine_distance(query_vector, row["embedding"])
            scored.append((distance, row_id))
        scored.sort(key=lambda item: item[0])
        top = scored[:n_results]
        ids = [row_id for _, row_id in top]
        distances = [distance for distance, _ in top]
        documents = [self._rows[row_id]["document"] for row_id in ids]
        metadatas = [self._rows[row_id]["metadata"] for row_id in ids]
        return {
            "ids": [ids],
            "distances": [distances],
            "documents": [documents],
            "metadatas": [metadatas],
        }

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