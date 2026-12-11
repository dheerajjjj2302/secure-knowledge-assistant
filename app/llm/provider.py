"""Provider-neutral LLM interface."""

from __future__ import annotations

from typing import Protocol

from app.llm.models import ModelAnswerPayload


class LLMAnswerProvider(Protocol):
    """Generate a structured grounded answer from prompts (extensible to Ollama, etc.)."""

    def generate_answer(
        self,
        *,
        query: str,
        user_prompt: str,
        system_instruction: str,
    ) -> ModelAnswerPayload:
        """Return parsed model output or raise :class:`app.llm.errors.LLMProviderError`."""