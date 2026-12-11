"""LangGraph node implementations."""

from __future__ import annotations

import logging
from typing import Any

from app.agent.deps import AgentDependencies, principal_from_state
from app.agent.routing import classify_intent
from app.agent.state import AgentState
from app.config import Settings, get_settings
from app.retrieval.models import EvidenceItem

_logger = logging.getLogger(__name__)


def make_nodes(deps: AgentDependencies, settings: Settings | None = None):
    settings = settings or get_settings()

    def route_question(state: AgentState) -> dict[str, Any]:
        intent, doc_id, section_id = classify_intent(state.get("original_query", ""))
        return {
            "intent": intent,
            "route_doc_id": doc_id,
            "route_section_id": section_id,
            "current_query": state.get("current_query") or state.get("original_query", ""),
        }

    def retrieve(state: AgentState) -> dict[str, Any]:
        principal = principal_from_state(state)
        query = state.get("current_query") or state.get("original_query", "")
        try:
            result = deps.search_fn(query, principal, settings=settings, top_k=8)
            evidence = list(result.evidence)
        except Exception as exc:
            _logger.exception("Agent retrieval failed")
            return {
                "retrieved_evidence": [],
                "error": str(exc.__class__.__name__),
            }
        return {"retrieved_evidence": evidence}

    def grade_evidence(state: AgentState) -> dict[str, Any]:
        evidence = tuple(state.get("retrieved_evidence") or [])
        question = state.get("original_query", "")
        try:
            grade = deps.grader.grade(question=question, evidence=evidence)
        except Exception:
            _logger.exception("Grading failed")
            return {
                "evidence_relevant": False,
                "grade_reason": "Grading failed",
                "supporting_evidence_ids": [],
                "error": "grading_failed",
            }
        return {
            "evidence_relevant": grade.relevant,
            "grade_reason": grade.reason,
            "supporting_evidence_ids": list(grade.supporting_evidence_ids),
        }

    def rewrite_query(state: AgentState) -> dict[str, Any]:
        original = state.get("original_query", "")
        current = state.get("current_query") or original
        rewrite_count = int(state.get("rewrite_count", 0))
        if rewrite_count >= 1:
            return {}
        try:
            rewritten = deps.rewriter.rewrite(original_query=original, current_query=current)
        except Exception:
            _logger.exception("Rewrite failed")
            return {
                "rewrite_count": rewrite_count + 1,
                "error": "rewrite_failed",
            }
        return {
            "rewritten_query": rewritten,
            "current_query": rewritten,
            "rewrite_count": rewrite_count + 1,
        }

    def generate_answer(state: AgentState) -> dict[str, Any]:
        original = state.get("original_query", "")
        evidence = _selected_evidence(state)
        try:
            response = deps.generate_fn(
                original,
                evidence,
                provider=deps.answer_provider,
                settings=settings,
            )
        except Exception:
            _logger.exception("Answer generation failed in agent")
            return {
                "answer": settings.refusal_message,
                "citations": [],
                "abstained": True,
                "error": "answer_failed",
            }
        return {
            "answer": response.answer,
            "citations": response.citations,
            "abstained": response.abstained,
        }

    def refuse(state: AgentState) -> dict[str, Any]:
        return {
            "answer": settings.refusal_message,
            "citations": [],
            "abstained": True,
        }

    def list_sources_node(state: AgentState) -> dict[str, Any]:
        principal = principal_from_state(state)
        result = deps.list_sources_fn(principal, settings=settings, record_audit=False)
        return {"source_list": result.model_dump(), "abstained": False, "answer": ""}

    def get_document_section_node(state: AgentState) -> dict[str, Any]:
        principal = principal_from_state(state)
        result = deps.get_section_fn(
            state.get("route_doc_id", ""),
            state.get("route_section_id", ""),
            principal,
            settings=settings,
            record_audit=False,
        )
        return {"document_section": result.model_dump(), "abstained": False, "answer": ""}

    def unsupported(state: AgentState) -> dict[str, Any]:
        return refuse(state)

    return {
        "route_question": route_question,
        "retrieve": retrieve,
        "grade_evidence": grade_evidence,
        "rewrite_query": rewrite_query,
        "generate_answer": generate_answer,
        "refuse": refuse,
        "list_sources_node": list_sources_node,
        "get_document_section_node": get_document_section_node,
        "unsupported": unsupported,
    }


def _selected_evidence(state: AgentState) -> tuple[EvidenceItem, ...]:
    evidence = tuple(state.get("retrieved_evidence") or [])
    if not state.get("evidence_relevant"):
        return ()
    allowed = set(state.get("supporting_evidence_ids") or [])
    if not allowed:
        return ()
    chosen = tuple(item for item in evidence if item.chunk_id in allowed)
    return chosen[:2]