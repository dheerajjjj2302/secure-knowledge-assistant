"""Local Sentence Transformers embedding service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from app.config import Settings, get_settings
from app.embeddings.errors import EmbeddingError

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


class SupportsEncode(Protocol):
    def encode(
        self,
        sentences: list[str],
        *,
        normalize_embeddings: bool = True,
        batch_size: int | None = None,
        show_progress_bar: bool = False,
    ): ...


_service: EmbeddingService | None = None


class EmbeddingService:
    """Generate dense vectors locally (no external embedding APIs)."""

    def __init__(
        self,
        model_name: str,
        *,
        batch_size: int = 32,
        model: SupportsEncode | None = None,
    ) -> None:
        self.model_name = model_name
        self.batch_size = batch_size
        self._model = model or self._load_model(model_name)

    @staticmethod
    def _load_model(model_name: str) -> SupportsEncode:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(model_name)

    @property
    def embedding_dimension(self) -> int:
        sample = self.embed_text("dimension probe")
        return len(sample)

    def embed_text(self, text: str) -> list[float]:
        normalized = _normalize_text(text)
        if not normalized:
            return []
        vectors = self.embed_documents([normalized])
        return vectors[0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        normalized = [_normalize_text(text) for text in texts]
        if not any(normalized):
            raise EmbeddingError("All input texts are empty after normalization")

        embeddings = self._model.encode(
            normalized,
            normalize_embeddings=True,
            batch_size=self.batch_size,
            show_progress_bar=False,
        )
        return _as_vector_rows(embeddings)


def get_embedding_service(settings: Settings | None = None) -> EmbeddingService:
    global _service
    if _service is None:
        settings = settings or get_settings()
        _service = EmbeddingService(
            model_name=settings.embedding_model_name,
            batch_size=settings.embedding_batch_size,
        )
    return _service


def clear_embedding_service() -> None:
    global _service
    _service = None


def _normalize_text(text: str) -> str:
    return " ".join(text.split())


def _as_vector_rows(embeddings: Any) -> list[list[float]]:
    if hasattr(embeddings, "tolist") and not isinstance(embeddings, list):
        return embeddings.tolist()
    return [vector.tolist() if hasattr(vector, "tolist") else list(vector) for vector in embeddings]