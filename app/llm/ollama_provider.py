"""Ollama answer provider."""

from __future__ import annotations

import logging

from app.config import Settings, get_settings
from app.llm.errors import LLMError, LLMProviderError
from app.llm.models import ModelAnswerPayload
from app.llm.ollama_client import OllamaClient, Transport
from app.llm.prompts import RESPONSE_JSON_SCHEMA
from app.llm.validation import parse_model_payload

_logger = logging.getLogger(__name__)

_provider: OllamaAnswerProvider | None = None


class OllamaAnswerProvider:
    """Grounded answer generation using a local Ollama model."""

    def __init__(self, client: OllamaClient) -> None:
        self._client = client

    @property
    def client(self) -> OllamaClient:
        return self._client

    @property
    def model_name(self) -> str:
        return self._client.model_name

    def generate_answer(
        self,
        *,
        query: str,
        user_prompt: str,
        system_instruction: str,
    ) -> ModelAnswerPayload:
        del query
        try:
            raw_text = self._client.complete(
                system=system_instruction,
                user=user_prompt,
                schema=RESPONSE_JSON_SCHEMA,
                temperature=self._client.temperature,
            )
        except LLMError:
            raise
        except Exception as exc:
            _logger.exception("Ollama generate_answer failed")
            raise LLMProviderError("Ollama request failed") from exc
        try:
            return parse_model_payload(raw_text)
        except Exception as exc:
            raise LLMProviderError("Ollama returned unparsable JSON") from exc


def get_ollama_provider(
    settings: Settings | None = None,
    *,
    transport: Transport | None = None,
) -> OllamaAnswerProvider:
    global _provider
    if transport is not None:
        settings = settings or get_settings()
        return OllamaAnswerProvider(OllamaClient.from_settings(settings, transport=transport))
    if _provider is None:
        settings = settings or get_settings()
        _provider = OllamaAnswerProvider(OllamaClient.from_settings(settings))
    return _provider


def clear_ollama_provider() -> None:
    global _provider
    _provider = None
