"""Indexing pipeline tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.embeddings.service import EmbeddingService
from app.indexing.service import index_knowledge_base
from app.ingestion.models import EXCLUDED_KNOWLEDGE_FILENAMES
from tests.unit.test_vectorstore import FakeClient
from app.vectorstore.repository import VectorStoreRepository


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DOCS = PROJECT_ROOT / "C2 Level _ Assessment" / "sample_docs"


class _FakeEmbedModel:
    def encode(self, sentences, *, normalize_embeddings=True, batch_size=None, show_progress_bar=False):
        return [[float(len(s))] * 3 for s in sentences]


@pytest.fixture
def fake_repo() -> VectorStoreRepository:
    return VectorStoreRepository(FakeClient(), "knowledge_prod")  # type: ignore[arg-type]


@pytest.fixture
def embedding_service() -> EmbeddingService:
    return EmbeddingService("fake", model=_FakeEmbedModel())


def test_phase4_output_indexed(sample_docs_path: Path, fake_repo: VectorStoreRepository, embedding_service: EmbeddingService) -> None:
    result = index_knowledge_base(
        sample_docs_path,
        embedding_service=embedding_service,
        repository=fake_repo,
    )
    assert result.documents_processed == 11
    assert result.team_counts.all == 5
    assert result.team_counts.finance == 3
    assert result.team_counts.hr == 3
    assert result.chunks_indexed == result.chunks_generated
    assert fake_repo.statistics().count == result.chunks_indexed


def test_leave_policy_v1_excluded_v2_indexed(
    sample_docs_path: Path,
    fake_repo: VectorStoreRepository,
    embedding_service: EmbeddingService,
) -> None:
    result = index_knowledge_base(
        sample_docs_path,
        embedding_service=embedding_service,
        repository=fake_repo,
    )
    indexed = fake_repo.query_with_filters(where={"doc_id": "hr-leave-policy"}, include=["metadatas"])
    versions = {metadata["version"] for metadata in indexed["metadatas"]}
    assert versions == {"2.0"}
    assert any("superseded" in skip.reason for skip in result.ingestion.skipped)


def test_answer_key_excluded_constant() -> None:
    assert EXCLUDED_KNOWLEDGE_FILENAMES == {"test_questions_all.md"}


def test_reindex_is_idempotent(
    sample_docs_path: Path,
    fake_repo: VectorStoreRepository,
    embedding_service: EmbeddingService,
) -> None:
    first = index_knowledge_base(sample_docs_path, embedding_service=embedding_service, repository=fake_repo)
    count_after_first = fake_repo.statistics().count
    second = index_knowledge_base(sample_docs_path, embedding_service=embedding_service, repository=fake_repo)
    assert second.chunks_indexed == first.chunks_indexed
    assert fake_repo.statistics().count == count_after_first


@pytest.fixture
def sample_docs_path() -> Path:
    return SAMPLE_DOCS