"""Local Ollama chat client (``/api/chat``)."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from app.config import Settings
from app.llm.errors import LLMProviderError

_logger = logging.getLogger(__name__)

Transport = Callable[[dict[str, Any], float], dict[str, Any]]


class _OllamaStatusError(Exception):
    def __init__(self, status: int) -> None:
        self.status = status
        super().__init__(f"Ollama HTTP {status}")


class OllamaClient:
    """JSON chat against a local Ollama server. Does not log prompts or completions."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float,
        temperature: float,
        max_output_tokens: int,
        keep_alive: str = "10m",
        transport: Transport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._keep_alive = keep_alive
        self._transport = transport or self._http_transport

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: Transport | None = None,
    ) -> OllamaClient:
        return cls(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model_name,
            timeout_seconds=settings.ollama_timeout_seconds,
            temperature=settings.ollama_temperature,
            max_output_tokens=settings.ollama_max_output_tokens,
            keep_alive=settings.ollama_keep_alive,
            transport=transport,
        )

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def temperature(self) -> float:
        return self._temperature

    def complete(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any] | None,
        temperature: float | None = None,
    ) -> str:
        """Return assistant text. Raises :class:`LLMProviderError` on transport failure."""
        payload = self._payload(
            system=system,
            user=user,
            schema=schema,
            temperature=self._temperature if temperature is None else temperature,
        )
        try:
            return self._post(payload)
        except _OllamaStatusError as exc:
            if exc.status == 400 and schema is not None:
                _logger.info("Ollama rejected JSON schema format; retrying with json mode")
                payload["format"] = "json"
                try:
                    return self._post(payload)
                except _OllamaStatusError as retry_exc:
                    raise LLMProviderError("Ollama request failed") from retry_exc
            raise LLMProviderError("Ollama request failed") from exc

    def _payload(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any] | None,
        temperature: float,
    ) -> dict[str, Any]:
        return {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "format": schema if schema is not None else "json",
            "keep_alive": self._keep_alive,
            "options": {
                "temperature": temperature,
                "num_predict": self._max_output_tokens,
            },
        }

    def _post(self, payload: dict[str, Any]) -> str:
        try:
            data = self._transport(payload, self._timeout_seconds)
        except _OllamaStatusError:
            raise
        except urllib.error.HTTPError as exc:
            raise _OllamaStatusError(exc.code) from exc
        except (TimeoutError, urllib.error.URLError, OSError) as exc:
            _logger.exception("Ollama connection failed")
            raise LLMProviderError("Ollama request failed") from exc
        except LLMProviderError:
            raise
        except Exception as exc:
            _logger.exception("Ollama request failed")
            raise LLMProviderError("Ollama request failed") from exc

        if not isinstance(data, dict):
            raise LLMProviderError("Ollama returned an unexpected response")
        if data.get("error"):
            _logger.error("Ollama response included an error field")
            raise LLMProviderError("Ollama request failed")
        message = data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LLMProviderError("Ollama returned empty response")
        return content

    def _http_transport(self, payload: dict[str, Any], timeout_seconds: float) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self._base_url}/api/chat",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            _logger.error("Ollama HTTP status %s", exc.code)
            raise _OllamaStatusError(exc.code) from exc
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMProviderError("Ollama returned unparsable JSON") from exc
        if not isinstance(parsed, dict):
            raise LLMProviderError("Ollama returned an unexpected response")
        return parsed
