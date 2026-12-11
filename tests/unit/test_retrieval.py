"""Retrieval behavior and quality tests."""

from __future__ import annotations

from datetime import date

import pytest
from app.auth.models import Principal
from app.config import Settings
from app.embeddings.service import EmbeddingService
from app.ingestion.models import DocumentChunk
from app.retrieval.errors import RetrievalDependencyError
from app.retrieval.reranker import RerankerService
from app.retrieval.service import search_knowledge
from app.vectorstore.repository import VectorStoreRepository
from tests.support.chroma_fake import FakeClient


class _FakeEmbedModel:
    calls = 0

    def encode(
        self,
        sentences,
        *,
        normalize_embeddings=True,
        batch_size=None,
        show_progress_bar=False,
    ):
        _FakeEmbedModel.calls += 1
        return [[1.0, 0.0, 0.0] for _ in sentences]


class _FakeCrossEncoder:
    def predict(self, sentences, *, batch_size=None, show_progress_bar=False):
        return [float(index) for index, _ in enumerate(sentences)]


class _BrokenReranker(RerankerService):
    def score_pairs(self, query: str, documents: list[str]) -> list[float]:
        raise RuntimeError("reranker down")


def _settings(**overrides) -> Settings:
    base = {
        "refusal_message": "I don't know",
        "retrieval_candidate_top_k": 20,
        "retrieval_final_top_k": 2,
        "reranker_enabled": True,
    }
    base.update(overrides)
    return Settings(**base)


def _chunk(chunk_id: str, content: str, *, team: str = "all") -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        chunk_index=0,
        doc_id="doc-a",
        title="Employee Handbook",
        team=team,  # type: ignore[arg-type]
        date=date(2026, 3, 1),
        version="2.1",
        status="current",
        section_title="17. Disciplinary",
        subsection_title="17.7 Fair process",
        content=content,
        source_filename="handbook.md",
    )


def _repo_with_chunks() -> VectorStoreRepository:
    client = FakeClient()
    repo = VectorStoreRepository(client, "knowledge_prod")  # type: ignore[arg-type]
    chunks = [
        (_chunk("a::0000", "appeal hearing companion", team="all"), [1.0, 0.0, 0.0]),
        (_chunk("b::0000", "unrelated section text", team="all"), [0.9, 0.1, 0.0]),
        (_chunk("c::0000", "another policy chunk", team="all"), [0.8, 0.2, 0.0]),
    ]
    for chunk, vector in chunks:
        repo.upsert_chunks([chunk], [vector])
    return repo


def _embed() -> EmbeddingService:
    _FakeEmbedModel.calls = 0
    return EmbeddingService("fake", model=_FakeEmbedModel())


def test_query_embedding_generated() -> None:
    repo = _repo_with_chunks()
    embed = _embed()
    result = search_knowledge(
        "disciplinary appeal",
        Principal(team="general", key_id="g"),
        embedding_service=embed,
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    assert _FakeEmbedModel.calls >= 1
    assert result.outcome == "success"


def test_candidate_metadata_preserved() -> None:
    repo = _repo_with_chunks()
    result = search_knowledge(
        "appeal",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(retrieval_final_top_k=5),
    )
    item = result.evidence[0]
    assert item.doc_id == "doc-a"
    assert item.title == "Employee Handbook"
    assert item.source_filename == "handbook.md"
    assert item.version == "2.1"
    assert item.section_title == "17. Disciplinary"
    assert item.subsection_title == "17.7 Fair process"
    assert item.chunk_id
    assert item.vector_distance is not None


def test_heading_overlap_outranks_a_higher_rerank_score() -> None:
    client = FakeClient()
    repo = VectorStoreRepository(client, "knowledge_prod")  # type: ignore[arg-type]
    specific = _chunk("specific::0000", "Work from another country for 20 days.").model_copy(
        update={"subsection_title": "5.3 Working from Another Location"}
    )
    nearby = _chunk("nearby::0000", "Teams are in the office three days a week.").model_copy(
        update={"subsection_title": "5.1 Our Hybrid Model"}
    )
    repo.upsert_chunks([specific, nearby], [[1.0, 0.0, 0.0], [0.9, 0.1, 0.0]])
    result = search_knowledge(
        "Can I work from another country?",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=True, model=_FakeCrossEncoder()),
        settings=_settings(retrieval_final_top_k=1),
    )
    assert result.evidence[0].chunk_id == "specific::0000"


def test_reranker_reorders_candidates() -> None:
    repo = _repo_with_chunks()
    result = search_knowledge(
        "another",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=True, model=_FakeCrossEncoder()),
        settings=_settings(retrieval_final_top_k=1),
    )
    assert result.reranker_enabled is True
    assert len(result.evidence) == 1
    assert result.evidence[0].rerank_score is not None


def test_reranking_can_be_disabled() -> None:
    repo = _repo_with_chunks()
    result = search_knowledge(
        "appeal",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    assert all(item.rerank_score is None for item in result.evidence)
    assert result.reranker_enabled is False


def test_final_top_k_respected() -> None:
    repo = _repo_with_chunks()
    result = search_knowledge(
        "policy",
        Principal(team="general", key_id="g"),
        top_k=2,
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    assert len(result.evidence) <= 2


def test_empty_query_returns_no_evidence() -> None:
    repo = _repo_with_chunks()
    result = search_knowledge(
        "   ",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    assert result.evidence == ()
    assert result.outcome == "not_found"


def test_no_matches_returns_empty_evidence() -> None:
    client = FakeClient()
    repo = VectorStoreRepository(client, "empty")  # type: ignore[arg-type]
    result = search_knowledge(
        "anything",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    assert result.evidence == ()
    assert result.outcome == "not_found"


def test_reranker_failure_falls_back_to_vector_order() -> None:
    repo = _repo_with_chunks()
    result = search_knowledge(
        "appeal",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=_BrokenReranker("fake", enabled=True, model=_FakeCrossEncoder()),
        settings=_settings(),
    )
    assert result.outcome == "success"
    assert result.evidence
    assert all(item.rerank_score is None for item in result.evidence)


def test_no_embeddings_in_evidence_payload() -> None:
    from dataclasses import fields

    repo = _repo_with_chunks()
    result = search_knowledge(
        "appeal",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=False),
        settings=_settings(),
    )
    result_field_names = {field.name for field in fields(result)}
    assert "embedding" not in result_field_names
    for item in result.evidence:
        item_field_names = {field.name for field in fields(item)}
        assert "embedding" not in item_field_names


def test_min_rerank_score_filters_results() -> None:
    repo = _repo_with_chunks()
    result = search_knowledge(
        "appeal",
        Principal(team="general", key_id="g"),
        embedding_service=_embed(),
        repository=repo,
        reranker=RerankerService("fake", enabled=True, model=_FakeCrossEncoder()),
        settings=_settings(retrieval_min_rerank_score=999.0, retrieval_final_top_k=5),
    )
    assert result.evidence == ()


def test_similarity_search_empty_where_rejected() -> None:
    repo = VectorStoreRepository(FakeClient(), "docs")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        repo.similarity_search(query_embedding=[1.0], n_results=1, where={})


def test_chroma_failure_surfaces_dependency_error() -> None:
    class BrokenRepo(VectorStoreRepository):
        def similarity_search(self, **kwargs):
            raise ConnectionError("chroma down")

    repo = BrokenRepo(FakeClient(), "x")  # type: ignore[arg-type]
    with pytest.raises(RetrievalDependencyError):
        search_knowledge(
            "q",
            Principal(team="general", key_id="g"),
            embedding_service=_embed(),
            repository=repo,
            reranker=RerankerService("fake", enabled=False),
            settings=_settings(),
        )