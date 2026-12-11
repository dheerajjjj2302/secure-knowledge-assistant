"""Answer provider used by the agent and POST /ask."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.llm.ollama_provider import get_ollama_provider
from app.llm.provider import LLMAnswerProvider


def get_answer_provider(settings: Settings | None = None) -> LLMAnswerProvider:
    """Return the local Ollama answer provider."""
    return get_ollama_provider(settings or get_settings())
