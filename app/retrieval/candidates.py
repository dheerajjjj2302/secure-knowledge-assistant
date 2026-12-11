"""Parse Chroma query results into retrieval candidates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.auth.authorization import can_access


@dataclass(frozen=True, slots=True)
class RetrievalCandidate:
    chunk_id: str
    content: str
    doc_id: str
    title: str
    team: str
    version: str
    date: str
    section_title: str
    subsection_title: str | None
    chunk_index: int
    source_filename: str
    status: str
    vector_distance: float | None


def candidates_from_chroma_query(raw: dict[str, Any]) -> list[RetrievalCandidate]:
    ids_nested = raw.get("ids") or []
    documents_nested = raw.get("documents") or []
    metadatas_nested = raw.get("metadatas") or []
    distances_nested = raw.get("distances") or []

    if not ids_nested:
        return []

    ids = ids_nested[0]
    documents = documents_nested[0] if documents_nested else []
    metadatas = metadatas_nested[0] if metadatas_nested else []
    distances = distances_nested[0] if distances_nested else []

    candidates: list[RetrievalCandidate] = []
    for index, chunk_id in enumerate(ids):
        metadata = metadatas[index] if index < len(metadatas) else None
        if not metadata:
            continue
        content = documents[index] if index < len(documents) else ""
        distance = float(distances[index]) if index < len(distances) else None
        subsection = metadata.get("subsection_title") or None
        if subsection == "":
            subsection = None
        candidates.append(
            RetrievalCandidate(
                chunk_id=chunk_id,
                content=content or "",
                doc_id=str(metadata.get("doc_id", "")),
                title=str(metadata.get("title", "")),
                team=str(metadata.get("team", "")),
                version=str(metadata.get("version", "")),
                date=str(metadata.get("date", "")),
                section_title=str(metadata.get("section_title", "")),
                subsection_title=subsection,
                chunk_index=int(metadata.get("chunk_index", 0)),
                source_filename=str(metadata.get("source_filename", "")),
                status=str(metadata.get("status", "")),
                vector_distance=distance,
            )
        )
    return candidates


def filter_authorized_candidates(
    principal_team: str,
    candidates: list[RetrievalCandidate],
) -> list[RetrievalCandidate]:
    """
    Defense-in-depth: drop hits that fail ``can_access`` or are not current.

    Unauthorized content must not proceed to reranking or the response payload.
    """
    authorized: list[RetrievalCandidate] = []
    for candidate in candidates:
        if candidate.status != "current":
            continue
        if candidate.team and not can_access(principal_team, candidate.team):
            continue
        authorized.append(candidate)
    return authorized