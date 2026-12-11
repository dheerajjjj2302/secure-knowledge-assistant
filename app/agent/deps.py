"""Injectable agent dependencies (for tests and runtime)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from app.agent.grading import EvidenceGrader, GeminiEvidenceGrader
from app.agent.rewriting import GeminiQueryRewriter, QueryRewriter
from app.auth.models import Principal
from app.config import Settings, get_settings
from app.documents.section_access import get_document_section
from app.documents.sources import list_sources
from app.llm.answer_generator import generate_grounded_answer
from app.llm.gemini_provider import get_gemini_provider
from app.llm.provider import LLMAnswerProvider
from app.retrieval.service import search_knowledge


@dataclass
class AgentDependencies:
    search_fn: Callable[..., Any]
    generate_fn: Callable[..., Any]
    grader: EvidenceGrader
    rewriter: QueryRewriter
    list_sources_fn: Callable[..., Any]
    get_section_fn: Callable[..., Any]
    answer_provider: LLMAnswerProvider


def default_agent_dependencies(settings: Settings | None = None) -> AgentDependencies:
    settings = settings or get_settings()
    provider = get_gemini_provider(settings)
    client = getattr(provider, "_client", None)
    if client is None:
        raise RuntimeError("Gemini provider client is required for default agent dependencies")
    return AgentDependencies(
        search_fn=search_knowledge,
        generate_fn=generate_grounded_answer,
        grader=GeminiEvidenceGrader(
            client,
            model_name=settings.gemini_model_name,
            timeout_seconds=settings.gemini_timeout_seconds,
        ),
        rewriter=GeminiQueryRewriter(
            client,
            model_name=settings.gemini_model_name,
            timeout_seconds=settings.gemini_timeout_seconds,
        ),
        list_sources_fn=list_sources,
        get_section_fn=get_document_section,
        answer_provider=provider,
    )


def principal_from_state(state: dict) -> Principal:
    return Principal(team=state["principal_team"], key_id=state["principal_key_id"])  # type: ignore[arg-type]