"""Gemini answer provider via google-genai."""

from __future__ import annotations

import logging
from typing import Any

from app.config import Settings, get_settings
from app.llm.errors import LLMConfigurationError, LLMProviderError
from app.llm.models import ModelAnswerPayload
from app.llm.prompts import RESPONSE_JSON_SCHEMA
from app.llm.validation import parse_model_payload

_logger = logging.getLogger(__name__)

_provider: GeminiAnswerProvider | None = None


class GeminiAnswerProvider:
    """Grounded answer generation using the ``google-genai`` SDK."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        temperature: float = 0.1,
        max_output_tokens: int = 1024,
        timeout_seconds: float = 60.0,
        client: Any | None = None,
    ) -> None:
        if not api_key.strip():
            raise LLMConfigurationError("GEMINI_API_KEY is required for Gemini provider")
        self._model_name = model_name
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._timeout_seconds = timeout_seconds
        self._client = client or self._create_client(api_key)

    @property
    def model_name(self) -> str:
        return self._model_name

    @staticmethod
    def _create_client(api_key: str):
        from google import genai

        return genai.Client(api_key=api_key)

    def generate_answer(
        self,
        *,
        query: str,
        user_prompt: str,
        system_instruction: str,
    ) -> ModelAnswerPayload:
        from google.genai import types

        try:
            response = self._client.models.generate_content(
                model=self._model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=self._temperature,
                    max_output_tokens=self._max_output_tokens,
                    response_mime_type="application/json",
                    response_json_schema=RESPONSE_JSON_SCHEMA,
                    http_options=types.HttpOptions(timeout=int(self._timeout_seconds * 1000)),
                ),
            )
        except Exception as exc:
            _logger.exception("Gemini generate_content failed")
            raise LLMProviderError("Gemini request failed") from exc

        raw_text = getattr(response, "text", None) or _extract_text(response)
        if not raw_text:
            raise LLMProviderError("Gemini returned empty response")
        try:
            return parse_model_payload(raw_text)
        except Exception as exc:
            raise LLMProviderError("Gemini returned unparsable JSON") from exc


def get_gemini_provider(settings: Settings | None = None) -> GeminiAnswerProvider:
    global _provider
    if _provider is None:
        settings = settings or get_settings()
        if not settings.gemini_api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured")
        _provider = GeminiAnswerProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model_name,
            temperature=settings.gemini_temperature,
            max_output_tokens=settings.gemini_max_output_tokens,
            timeout_seconds=settings.gemini_timeout_seconds,
        )
    return _provider


def clear_gemini_provider() -> None:
    global _provider
    _provider = None


def _extract_text(response: Any) -> str:
    candidates = getattr(response, "candidates", None) or []
    for candidate in candidates:
        content = getattr(candidate, "content", None)
        parts = getattr(content, "parts", None) if content else None
        if not parts:
            continue
        for part in parts:
            text = getattr(part, "text", None)
            if text:
                return text
    return ""