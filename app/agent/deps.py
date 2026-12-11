"""Injectable agent dependencies (for tests and runtime)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agent.grading import EvidenceGrader, OllamaEvidenceGrader
from app.agent.rewriting import OllamaQueryRewriter, QueryRewriter
from app.auth.models import Principal
from app.config import Settings, get_settings
from app.documents.section_access import get_document_section
from app.documents.sources import list_sources
from app.llm.answer_generator import generate_grounded_answer
from app.llm.factory import get_answer_provider
from app.llm.ollama_provider import OllamaAnswerProvider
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
    provider = get_answer_provider(settings)
    if not isinstance(provider, OllamaAnswerProvider):
        raise RuntimeError("Ollama provider is required for the agent")
    client = provider.client
    return AgentDependencies(
        search_fn=search_knowledge,
        generate_fn=generate_grounded_answer,
        grader=OllamaEvidenceGrader(client),
        rewriter=OllamaQueryRewriter(client),
        list_sources_fn=list_sources,
        get_section_fn=get_document_section,
        answer_provider=provider,
    )


def principal_from_state(state: dict) -> Principal:
    return Principal(team=state["principal_team"], key_id=state["principal_key_id"])  # type: ignore[arg-type]