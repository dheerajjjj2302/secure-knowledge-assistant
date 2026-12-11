"""Retrieval-layer errors (no sensitive document details in messages)."""


class RetrievalError(Exception):
    """Base retrieval failure surfaced to callers without internal details."""


class InvalidPrincipalError(RetrievalError):
    """Authenticated principal is missing or not a valid team principal."""


class RetrievalAuthorizationError(RetrievalError):
    """Cannot construct a safe authorized filter for the principal."""


class RetrievalDependencyError(RetrievalError):
    """Embedding, vector store, or reranker dependency failed."""