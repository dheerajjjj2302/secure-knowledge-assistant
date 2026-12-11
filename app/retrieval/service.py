"""Authorization-aware knowledge search (embed → filter → retrieve → rerank)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.audit.logger import record_audit_event
from app.auth.authorization import is_valid_principal_team
from app.auth.models import Principal
from app.config import Settings, get_settings
from app.embeddings.errors import EmbeddingError
from app.embeddings.service import EmbeddingService, get_embedding_service
from app.retrieval.candidates import (
    RetrievalCandidate,
    candidates_from_chroma_query,
    filter_authorized_candidates,
)
from app.retrieval.errors import (
    InvalidPrincipalError,
    RetrievalAuthorizationError,
    RetrievalDependencyError,
)
from app.retrieval.filters import build_authorized_chroma_filter
from app.retrieval.lexical import lexical_bonuses
from app.retrieval.models import EvidenceItem, SearchKnowledgeResult
from app.retrieval.reranker import RerankerService, get_reranker_service
from app.vectorstore.client import create_chroma_client
from app.vectorstore.repository import VectorStoreRepository

_logger = logging.getLogger(__name__)

AUDIT_TOOL = "search_knowledge"


def search_knowledge(
    query: str,
    principal: Principal,
    *,
    top_k: int | None = None,
    embedding_service: EmbeddingService | None = None,
    repository: VectorStoreRepository | None = None,
    reranker: RerankerService | None = None,
    settings: Settings | None = None,
) -> SearchKnowledgeResult:
    """
    Search the knowledge base for ``principal``.

    The caller's team is taken only from ``principal`` (Phase 2). No caller-supplied
  team override is accepted.
    """
    settings = settings or get_settings()
    embedding_service = embedding_service or get_embedding_service(settings)
    reranker = reranker if reranker is not None else get_reranker_service(settings)

    if repository is None:
        client = create_chroma_client(settings)
        repository = VectorStoreRepository(client, settings.chroma_collection)

    normalized_query = _normalize_query(query)
    final_top_k = top_k if top_k is not None else settings.retrieval_final_top_k
    candidate_top_k = settings.retrieval_candidate_top_k

    collection_name = repository.collection_name
    embedding_model = embedding_service.model_name
    reranker_model = reranker.model_name if reranker.enabled else None

    try:
        _validate_principal(principal)
    except InvalidPrincipalError:
        record_audit_event(None, AUDIT_TOOL, normalized_query or None, "denied")
        return _empty_result(
            query=normalized_query,
            outcome="denied",
            embedding_model=embedding_model,
            collection_name=collection_name,
            reranker_enabled=reranker.enabled,
            reranker_model=reranker_model,
            failures=("invalid_principal",),
        )

    principal_team = principal.team

    if not normalized_query:
        record_audit_event(principal_team, AUDIT_TOOL, "", "not_found")
        return _empty_result(
            query="",
            outcome="not_found",
            embedding_model=embedding_model,
            collection_name=collection_name,
            reranker_enabled=reranker.enabled,
            reranker_model=reranker_model,
        )

    try:
        chroma_filter = build_authorized_chroma_filter(principal_team)
    except RetrievalAuthorizationError as exc:
        _logger.warning("Retrieval filter failed for principal team=%s: %s", principal_team, exc)
        record_audit_event(principal_team, AUDIT_TOOL, normalized_query, "denied")
        return _empty_result(
            query=normalized_query,
            outcome="denied",
            embedding_model=embedding_model,
            collection_name=collection_name,
            reranker_enabled=reranker.enabled,
            reranker_model=reranker_model,
            failures=("authorization_filter",),
        )

    try:
        query_vector = embedding_service.embed_text(normalized_query)
    except EmbeddingError as exc:
        _logger.exception("Query embedding failed")
        record_audit_event(principal_team, AUDIT_TOOL, normalized_query, "error")
        raise RetrievalDependencyError("Query embedding failed") from exc

    if not query_vector:
        record_audit_event(principal_team, AUDIT_TOOL, normalized_query, "not_found")
        return _empty_result(
            query=normalized_query,
            outcome="not_found",
            embedding_model=embedding_model,
            collection_name=collection_name,
            reranker_enabled=reranker.enabled,
            reranker_model=reranker_model,
        )

    try:
        raw = repository.similarity_search(
            query_embedding=query_vector,
            n_results=candidate_top_k,
            where=chroma_filter,
        )
    except Exception as exc:
        _logger.exception("ChromaDB similarity search failed")
        record_audit_event(principal_team, AUDIT_TOOL, normalized_query, "error")
        raise RetrievalDependencyError("Vector search failed") from exc

    candidates = filter_authorized_candidates(
        principal_team,
        candidates_from_chroma_query(raw),
    )

    if not candidates:
        record_audit_event(principal_team, AUDIT_TOOL, normalized_query, "not_found")
        return _empty_result(
            query=normalized_query,
            outcome="not_found",
            embedding_model=embedding_model,
            collection_name=collection_name,
            reranker_enabled=reranker.enabled,
            reranker_model=reranker_model,
        )

    ranked = _rank_candidates(
        normalized_query,
        candidates,
        reranker=reranker,
        min_rerank_score=settings.retrieval_min_rerank_score,
    )
    evidence = tuple(_to_evidence(item) for item in ranked[:final_top_k])

    record_audit_event(principal_team, AUDIT_TOOL, normalized_query, "success")
    return SearchKnowledgeResult(
        query=normalized_query,
        evidence=evidence,
        outcome="success",
        embedding_model=embedding_model,
        collection_name=collection_name,
        candidate_count=len(candidates),
        reranker_enabled=reranker.enabled and reranker.is_active,
        reranker_model=reranker_model,
    )


def _validate_principal(principal: Principal) -> None:
    if not is_valid_principal_team(principal.team):
        raise InvalidPrincipalError("Invalid principal team")


def _normalize_query(query: str) -> str:
    return " ".join(query.split())


@dataclass(slots=True)
class _RankedCandidate:
    candidate: RetrievalCandidate
    rerank_score: float | None
    lexical_bonus: float = 0.0


def _rank_candidates(
    query: str,
    candidates: list[RetrievalCandidate],
    *,
    reranker: RerankerService,
    min_rerank_score: float | None,
) -> list[_RankedCandidate]:
    bonuses = lexical_bonuses(
        query,
        [
            (f"{candidate.section_title} {candidate.subsection_title or ''}", candidate.content)
            for candidate in candidates
        ],
    )
    shortlist = _shortlist(bonuses)
    scores = [None for _ in candidates]
    short_scores = _rerank_scores(query, [candidates[index] for index in shortlist], reranker)
    for index, score in zip(shortlist, short_scores, strict=True):
        scores[index] = score
    keep_unscored = not reranker.enabled
    ranked = []
    for candidate, score, bonus in zip(candidates, scores, bonuses, strict=True):
        if score is None and bonus <= 0 and not keep_unscored:
            continue
        ranked.append(
            _RankedCandidate(candidate=candidate, rerank_score=score, lexical_bonus=bonus)
        )
    if min_rerank_score is not None:
        ranked = [
            row
            for row in ranked
            if row.rerank_score is not None and row.rerank_score >= min_rerank_score
        ]
    ranked.sort(key=_blend_key, reverse=True)
    return ranked


def _shortlist(bonuses: list[float], limit: int = 24) -> list[int]:
    """Heading matches plus the nearest vector hits, so reranking stays small."""
    chosen: list[int] = []
    seen: set[int] = set()
    by_bonus = sorted(range(len(bonuses)), key=lambda index: bonuses[index], reverse=True)
    lexical_limit = limit // 2
    for index in by_bonus:
        if bonuses[index] <= 0 or len(chosen) >= lexical_limit:
            break
        chosen.append(index)
        seen.add(index)
    for index in range(len(bonuses)):
        if index in seen:
            continue
        chosen.append(index)
        if len(chosen) >= limit:
            break
    return chosen


def _rerank_scores(
    query: str,
    candidates: list[RetrievalCandidate],
    reranker: RerankerService,
) -> list[float | None]:
    if not reranker.enabled:
        return [None for _ in candidates]
    try:
        reranker.ensure_loaded()
        return list(reranker.score_pairs(query, [candidate.content for candidate in candidates]))
    except Exception:
        _logger.exception("Reranker failed; falling back to heading overlap")
        return [None for _ in candidates]


def _blend_key(row: _RankedCandidate) -> float:
    rerank = row.rerank_score if row.rerank_score is not None else 0.0
    return rerank + row.lexical_bonus


def _to_evidence(row: _RankedCandidate) -> EvidenceItem:
    candidate = row.candidate
    return EvidenceItem(
        chunk_id=candidate.chunk_id,
        doc_id=candidate.doc_id,
        title=candidate.title,
        source_filename=candidate.source_filename,
        version=candidate.version,
        team=candidate.team,
        date=candidate.date,
        section_title=candidate.section_title,
        subsection_title=candidate.subsection_title,
        chunk_index=candidate.chunk_index,
        content=candidate.content,
        vector_distance=candidate.vector_distance,
        rerank_score=row.rerank_score,
    )


def _empty_result(
    *,
    query: str,
    outcome,
    embedding_model: str,
    collection_name: str,
    reranker_enabled: bool,
    reranker_model: str | None,
    failures: tuple[str, ...] = (),
) -> SearchKnowledgeResult:
    return SearchKnowledgeResult(
        query=query,
        evidence=(),
        outcome=outcome,
        embedding_model=embedding_model,
        collection_name=collection_name,
        candidate_count=0,
        reranker_enabled=reranker_enabled,
        reranker_model=reranker_model,
        failures=failures,
    )