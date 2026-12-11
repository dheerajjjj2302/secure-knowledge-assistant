"""Local cross-encoder reranking (no external reranking APIs)."""

from __future__ import annotations

from typing import Protocol

from app.config import Settings, get_settings


class SupportsCrossEncode(Protocol):
    def predict(
        self,
        sentences: list[tuple[str, str]],
        *,
        batch_size: int | None = None,
        show_progress_bar: bool = False,
    ): ...


_reranker: RerankerService | None = None


class RerankerService:
    """Rerank retrieval candidates with a local cross-encoder model."""

    def __init__(
        self,
        model_name: str,
        *,
        enabled: bool = True,
        batch_size: int = 16,
        model: SupportsCrossEncode | None = None,
    ) -> None:
        self.model_name = model_name
        self.enabled = enabled
        self.batch_size = batch_size
        self._model = model

    @property
    def is_active(self) -> bool:
        return self.enabled and self._model is not None

    def ensure_loaded(self) -> None:
        if not self.enabled:
            return
        if self._model is None:
            self._model = self._load_model(self.model_name)

    @staticmethod
    def _load_model(model_name: str) -> SupportsCrossEncode:
        from sentence_transformers import CrossEncoder

        return CrossEncoder(model_name)

    def score_pairs(self, query: str, documents: list[str]) -> list[float]:
        """Return reranker relevance scores (higher is more relevant)."""
        if not documents:
            return []
        if not self.enabled:
            raise RuntimeError("Reranker is disabled")
        self.ensure_loaded()
        assert self._model is not None
        pairs = [(query, document) for document in documents]
        scores = self._model.predict(
            pairs,
            batch_size=self.batch_size,
            show_progress_bar=False,
        )
        return [float(score) for score in scores]


def get_reranker_service(settings: Settings | None = None) -> RerankerService:
    global _reranker
    if _reranker is None:
        settings = settings or get_settings()
        _reranker = RerankerService(
            model_name=settings.reranker_model_name,
            enabled=settings.reranker_enabled,
            batch_size=settings.reranker_batch_size,
        )
    return _reranker


def clear_reranker_service() -> None:
    global _reranker
    _reranker = None