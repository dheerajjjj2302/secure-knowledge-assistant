"""Local embedding generation."""

from app.embeddings.errors import EmbeddingError
from app.embeddings.service import EmbeddingService, clear_embedding_service, get_embedding_service

__all__ = [
    "EmbeddingError",
    "EmbeddingService",
    "clear_embedding_service",
    "get_embedding_service",
]