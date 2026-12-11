"""Embedding service unit tests."""

from __future__ import annotations

import numpy as np
import pytest

from app.embeddings.errors import EmbeddingError
from app.embeddings.service import EmbeddingService, clear_embedding_service, get_embedding_service
from app.config import clear_settings_cache


class _FakeModel:
    def __init__(self) -> None:
        self.encode_calls = 0

    def encode(
        self,
        sentences: list[str],
        *,
        normalize_embeddings: bool = True,
        batch_size: int | None = None,
        show_progress_bar: bool = False,
    ):
        self.encode_calls += 1
        return np.array([[float(len(text)), 1.0, 2.0] for text in sentences])


def test_embed_text_returns_vector() -> None:
    service = EmbeddingService("fake-model", model=_FakeModel())
    vector = service.embed_text("hello world")
    assert vector == [11.0, 1.0, 2.0]


def test_embed_documents_batch_count() -> None:
    model = _FakeModel()
    service = EmbeddingService("fake-model", model=model)
    vectors = service.embed_documents(["one", "two words"])
    assert len(vectors) == 2
    assert model.encode_calls == 1


def test_empty_single_text_returns_empty_vector() -> None:
    service = EmbeddingService("fake-model", model=_FakeModel())
    assert service.embed_text("   ") == []


def test_empty_batch_raises() -> None:
    service = EmbeddingService("fake-model", model=_FakeModel())
    with pytest.raises(EmbeddingError):
        service.embed_documents(["", "  "])


def test_consistent_dimensions() -> None:
    service = EmbeddingService("fake-model", model=_FakeModel())
    assert len(service.embed_text("alpha")) == len(service.embed_text("longer input text"))


def test_model_reused_not_reloaded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", "fake-model")
    clear_settings_cache()
    clear_embedding_service()

    fake = _FakeModel()

    def _factory(_name: str):
        return fake

    monkeypatch.setattr(
        "app.embeddings.service.EmbeddingService._load_model",
        staticmethod(_factory),
    )
    first = get_embedding_service()
    second = get_embedding_service()
    assert first is second
    first.embed_text("reuse")
    second.embed_text("again")
    assert fake.encode_calls == 2