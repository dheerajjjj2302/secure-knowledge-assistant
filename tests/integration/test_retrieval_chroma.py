"""Optional live Chroma retrieval integration tests."""

from __future__ import annotations

import os

import pytest

from app.auth.models import Principal
from app.config import Settings, get_settings
from app.embeddings.service import EmbeddingService, clear_embedding_service
from app.retrieval.reranker import RerankerService, clear_reranker_service
from app.retrieval.service import search_knowledge
from app.vectorstore.client import create_chroma_client
from app.vectorstore.repository import VectorStoreRepository

pytestmark = pytest.mark.skipif(
    os.environ.get("CHROMA_INTEGRATION") != "1",
    reason="Set CHROMA_INTEGRATION=1 with a running Chroma server and indexed collection",
)


@pytest.fixture
def live_settings() -> Settings:
    return get_settings()


def test_live_search_returns_authorized_results(live_settings: Settings) -> None:
    clear_embedding_service()
    clear_reranker_service()
    client = create_chroma_client(live_settings)
    repo = VectorStoreRepository(client, live_settings.chroma_collection)
    embed = EmbeddingService(
        live_settings.embedding_model_name,
        batch_size=live_settings.embedding_batch_size,
    )
    reranker = RerankerService(
        live_settings.reranker_model_name,
        enabled=live_settings.reranker_enabled,
        batch_size=live_settings.reranker_batch_size,
    )
    result = search_knowledge(
        "annual leave entitlement",
        Principal(team="hr", key_id="integration"),
        embedding_service=embed,
        repository=repo,
        reranker=reranker,
        settings=live_settings,
    )
    assert result.outcome in {"success", "not_found"}
    for item in result.evidence:
        assert item.team in {"hr", "all"}