"""Authorization and filter security tests for retrieval."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from app.auth.authorization import visible_document_teams
from app.auth.models import Principal
from app.config import Settings
from app.embeddings.service import EmbeddingService
from app.ingestion.models import DocumentChunk
from app.retrieval.errors import RetrievalAuthorizationError
from app.retrieval.filters import build_authorized_chroma_filter
from app.retrieval.reranker import RerankerService
from app.retrieval.service import search_knowledge
from app.vectorstore.repository import VectorStoreRepository
from tests.support.chroma_fake import FakeClient


class _FakeEmbedModel:
    def encode(
        self,
        sentences,
        *,
        normalize_embeddings=True,
        batch_size=None,
        show_progress_bar=False,
    ):
        return [[1.0, 0.0, 0.0] for _ in sentences]


class _TrackingReranker(RerankerService):
    def __init__(self) -> None:
        super().__init__("fake-reranker", enabled=True, model=_FakeCrossEncoder())
        self.seen_documents: list[str] = []

    def score_pairs(self, query: str, documents: list[str]) -> list[float]:
        self.seen_documents.extend(documents)
        return super().score_pairs(query, documents)


class _FakeCrossEncoder:
    def predict(self, sentences, *, batch_size=None, show_progress_bar=False):
        return [float(len(pair[1])) for pair in sentences]


def _chunk(
    chunk_id: str,
    *,
    doc_id: str,
    team: str,
    content: str,
    status: str = "current",
) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        chunk_index=0,
        doc_id=doc_id,
        title=f"Title {doc_id}",
        team=team,  # type: ignore[arg-type]
        date=date(2026, 1, 1),
        version="1.0",
        status=status,  # type: ignore[arg-type]
        section_title="Section",
        content=content,
        source_filename=f"{doc_id}.md",
    )


def _seed(repo: VectorStoreRepository) -> FakeClient:
    client: FakeClient = repo._client  # type: ignore[attr-defined]
    chunks = [
        (
            _chunk("hr::salary::0000", doc_id="hr-salary", team="hr", content="salary bands confidential"),
            [1.0, 0.0, 0.0],
        ),
        (
            _chunk("fin::exp::0000", doc_id="finance-expense", team="finance", content="expense policy limits"),
            [0.0, 1.0, 0.0],
        ),
        (
            _chunk("all::hol::0000", doc_id="holiday", team="all", content="public holiday calendar"),
            [0.0, 0.0, 1.0],
        ),
        (
            _chunk("hr::leave::0000", doc_id="leave-old", team="hr", content="superseded leave", status="superseded"),
            [0.5, 0.5, 0.0],
        ),
    ]
    for chunk, vector in chunks:
        repo.upsert_chunks([chunk], [vector])
    return client


def _settings() -> Settings:
    return Settings(
        refusal_message="I don't know",
        retrieval_candidate_top_k=20,
        retrieval_final_top_k=5,
        reranker_enabled=True,
    )


def _embed_service() -> EmbeddingService:
    return EmbeddingService("fake", model=_FakeEmbedModel())


@pytest.mark.parametrize(
    ("principal_team", "expected_teams"),
    [
        ("hr", {"hr", "all"}),
        ("finance", {"finance", "all"}),
        ("general", {"all"}),
    ],
)
def test_chroma_filter_matches_visibility_matrix(
    principal_team: str,
    expected_teams: set[str],
) -> None:
    clause = build_authorized_chroma_filter(principal_team)
    assert clause["$and"][0] == {"status": {"$eq": "current"}}
    team_part = clause["$and"][1]
    if "$in" in team_part["team"]:
        assert set(team_part["team"]["$in"]) == expected_teams
    else:
        assert {team_part["team"]} == expected_teams
    assert visible_document_teams(principal_team) == frozenset(expected_teams)


@pytest.mark.parametrize(
    ("principal_team", "forbidden_substring"),
    [
        ("hr", "expense policy"),
        ("finance", "salary bands"),
        ("general", "salary bands"),
        ("general", "expense policy"),
    ],
)
def test_cross_team_documents_not_returned(
    principal_team: str,
    forbidden_substring: str,
) -> None:
    client = FakeClient()
    repo = VectorStoreRepository(client, "knowledge_prod")  # type: ignore[arg-type]
    chroma_client = _seed(repo)
    principal = Principal(team=principal_team, key_id="test")  # type: ignore[arg-type]

    result = search_knowledge(
        "policy",
        principal,
        embedding_service=_embed_service(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )

    joined = " ".join(item.content for item in result.evidence).lower()
    assert forbidden_substring not in joined
    assert chroma_client.collections["knowledge_prod"].last_query_where is not None


def test_hr_retrieves_hr_and_general() -> None:
    client = FakeClient()
    repo = VectorStoreRepository(client, "knowledge_prod")  # type: ignore[arg-type]
    _seed(repo)
    result = search_knowledge(
        "salary",
        Principal(team="hr", key_id="hr"),
        embedding_service=_embed_service(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    teams = {item.team for item in result.evidence}
    assert "hr" in teams or any("salary" in item.content for item in result.evidence)
    assert all(t in {"hr", "all"} for t in teams)


def test_finance_retrieves_finance_and_general() -> None:
    client = FakeClient()
    repo = VectorStoreRepository(client, "knowledge_prod")  # type: ignore[arg-type]
    _seed(repo)
    result = search_knowledge(
        "expense",
        Principal(team="finance", key_id="fin"),
        embedding_service=_embed_service(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    assert all(item.team in {"finance", "all"} for item in result.evidence)


def test_superseded_status_never_returned() -> None:
    client = FakeClient()
    repo = VectorStoreRepository(client, "knowledge_prod")  # type: ignore[arg-type]
    _seed(repo)
    result = search_knowledge(
        "superseded leave",
        Principal(team="hr", key_id="hr"),
        embedding_service=_embed_service(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    assert all("superseded leave" not in item.content for item in result.evidence)


def test_invalid_principal_rejected() -> None:
    repo = VectorStoreRepository(FakeClient(), "knowledge_prod")  # type: ignore[arg-type]
    principal = Principal(team="admin", key_id="x")  # type: ignore[arg-type]
    result = search_knowledge(
        "hello",
        principal,
        embedding_service=_embed_service(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    assert result.outcome == "denied"
    assert result.evidence == ()


def test_filter_build_fails_closed_for_invalid_team() -> None:
    with pytest.raises(RetrievalAuthorizationError):
        build_authorized_chroma_filter("intruder")


def test_similarity_search_requires_where_clause() -> None:
    repo = VectorStoreRepository(FakeClient(), "docs")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="where clause"):
        repo.similarity_search(query_embedding=[1.0], n_results=5, where={})


def test_no_unrestricted_query_without_where_predicate() -> None:
    client = FakeClient()
    repo = VectorStoreRepository(client, "knowledge_prod")  # type: ignore[arg-type]
    _seed(repo)
    search_knowledge(
        "holiday",
        Principal(team="general", key_id="g"),
        embedding_service=_embed_service(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    where = client.collections["knowledge_prod"].last_query_where
    assert where is not None
    assert "$and" in where
    assert {"status": {"$eq": "current"}} in where["$and"]


def test_unauthorized_chunks_do_not_reach_reranker() -> None:
    repo = VectorStoreRepository(FakeClient(), "knowledge_prod")  # type: ignore[arg-type]
    tracking = _TrackingReranker()
    principal = Principal(team="finance", key_id="fin")

    # Simulate a store layer bug returning an HR hit in raw results.
    poison = {
        "ids": [["hr::salary::0000"]],
        "documents": [["salary bands confidential"]],
        "metadatas": [[{
            "doc_id": "hr-salary",
            "title": "Salary",
            "team": "hr",
            "date": "2026-01-01",
            "version": "1.0",
            "status": "current",
            "section_title": "Section",
            "subsection_title": "",
            "chunk_index": 0,
            "source_filename": "hr.md",
        }]],
        "distances": [[0.1]],
    }
    repo.similarity_search = MagicMock(return_value=poison)  # type: ignore[method-assign]

    result = search_knowledge(
        "salary bands",
        principal,
        embedding_service=_embed_service(),
        repository=repo,
        reranker=tracking,
        settings=_settings(),
    )

    assert tracking.seen_documents == []
    assert result.evidence == ()
    assert result.outcome == "not_found"