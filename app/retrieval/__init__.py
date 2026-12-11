"""Secure retrieval with authorization filters and local reranking."""

from app.retrieval.models import EvidenceItem, SearchKnowledgeResult
from app.retrieval.service import search_knowledge

__all__ = ["EvidenceItem", "SearchKnowledgeResult", "search_knowledge"]