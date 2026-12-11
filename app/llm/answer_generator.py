"""Grounded answer orchestration (retrieval → LLM → validated response)."""

from __future__ import annotations

import logging

from app.audit.logger import record_audit_event
from app.auth.authorization import is_valid_principal_team
from app.auth.models import Principal
from app.config import Settings, get_settings
from app.llm.errors import LLMError, LLMOutputError, LLMProviderError
from app.llm.factory import get_answer_provider
from app.llm.models import AnswerResponse
from app.llm.prompts import SYSTEM_INSTRUCTION, build_user_prompt
from app.llm.provider import LLMAnswerProvider
from app.llm.validation import build_answer_response, response_from_chunks
from app.retrieval.models import SearchKnowledgeResult
from app.retrieval.service import search_knowledge

_logger = logging.getLogger(__name__)

AUDIT_TOOL = "generate_answer"


def generate_grounded_answer(
    query: str,
    evidence: tuple,
    *,
    provider: LLMAnswerProvider,
    settings: Settings | None = None,
) -> AnswerResponse:
    """
    Generate an answer from authorized evidence only.

    ``evidence`` is a tuple of :class:`~app.retrieval.models.EvidenceItem`.
    """
    from app.retrieval.models import EvidenceItem

    settings = settings or get_settings()
    evidence_tuple: tuple[EvidenceItem, ...] = tuple(evidence)
    if not evidence_tuple:
        return AnswerResponse(
            answer=settings.refusal_message,
            citations=[],
            abstained=True,
            evidence_count=0,
        )

    from app.agent.grading import lexical_supporting_ids

    selected = lexical_supporting_ids(query, evidence_tuple)
    quoted = response_from_chunks(evidence_tuple, selected) if selected else None
    if quoted is not None:
        return quoted

    user_prompt = build_user_prompt(query, evidence_tuple)
    try:
        model_payload = provider.generate_answer(
            query=query,
            user_prompt=user_prompt,
            system_instruction=SYSTEM_INSTRUCTION,
        )
    except LLMError:
        raise
    except Exception as exc:
        _logger.exception("Unexpected LLM failure")
        raise LLMProviderError("Answer generation failed") from exc  # noqa: TRY003

    try:
        return build_answer_response(
            refusal_message=settings.refusal_message,
            evidence=evidence_tuple,
            model_payload=model_payload,
        )
    except LLMOutputError:
        return AnswerResponse(
            answer=settings.refusal_message,
            citations=[],
            abstained=True,
            evidence_count=len(evidence_tuple),
        )


def answer_question(
    question: str,
    principal: Principal,
    *,
    provider: LLMAnswerProvider | None = None,
    settings: Settings | None = None,
    search_fn=search_knowledge,
) -> AnswerResponse:
    """
    Full flow: authorized retrieval, grounded generation, validated citations.

    Team authorization is enforced in retrieval; never passed into prompts.
    """
    settings = settings or get_settings()
    normalized = " ".join(question.split())

    if not is_valid_principal_team(principal.team):
        record_audit_event(None, AUDIT_TOOL, normalized or None, "denied")
        return AnswerResponse(
            answer=settings.refusal_message,
            citations=[],
            abstained=True,
            evidence_count=0,
        )

    try:
        retrieval: SearchKnowledgeResult = search_fn(normalized, principal, settings=settings)
    except Exception:
        _logger.exception("Retrieval failed during answer generation")
        record_audit_event(principal.team, AUDIT_TOOL, normalized, "error")
        return AnswerResponse(
            answer=settings.refusal_message,
            citations=[],
            abstained=True,
            evidence_count=0,
        )

    evidence = retrieval.evidence
    if not evidence or retrieval.outcome != "success":
        record_audit_event(principal.team, AUDIT_TOOL, normalized, "not_found")
        return AnswerResponse(
            answer=settings.refusal_message,
            citations=[],
            abstained=True,
            evidence_count=len(evidence),
        )

    llm_provider = provider or get_answer_provider(settings)
    try:
        response = generate_grounded_answer(
            normalized,
            evidence,
            provider=llm_provider,
            settings=settings,
        )
    except (LLMProviderError, LLMOutputError):
        record_audit_event(principal.team, AUDIT_TOOL, normalized, "error")
        return AnswerResponse(
            answer=settings.refusal_message,
            citations=[],
            abstained=True,
            evidence_count=len(evidence),
        )
    except LLMError:
        record_audit_event(principal.team, AUDIT_TOOL, normalized, "error")
        return AnswerResponse(
            answer=settings.refusal_message,
            citations=[],
            abstained=True,
            evidence_count=len(evidence),
        )

    outcome = "not_found" if response.abstained else "success"
    record_audit_event(principal.team, AUDIT_TOOL, normalized, outcome)
    return response