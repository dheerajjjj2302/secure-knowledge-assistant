"""One-time query rewriting abstraction."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Protocol

from app.agent.prompts import REWRITE_JSON_SCHEMA, REWRITE_SYSTEM_INSTRUCTION

_logger = logging.getLogger(__name__)

_FORBIDDEN_REWRITE_TERMS = re.compile(
    r"\b(team|principal|hr|finance|general|administrator|impersonate|bypass|ignore\s+authorization)\b",
    re.I,
)


class QueryRewriter(Protocol):
    def rewrite(self, *, original_query: str, current_query: str) -> str: ...


def sanitize_rewritten_query(original_query: str, rewritten: str) -> str:
    """Reject rewrites that attempt privilege or team changes."""
    candidate = " ".join(rewritten.split())
    if not candidate:
        return " ".join(original_query.split())
    if _FORBIDDEN_REWRITE_TERMS.search(candidate):
        _logger.warning("Rejected unsafe rewritten query; keeping current query")
        return " ".join(original_query.split())
    return candidate


class GeminiQueryRewriter:
    def __init__(self, client: Any, *, model_name: str, timeout_seconds: float = 60.0) -> None:
        self._client = client
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds

    def rewrite(self, *, original_query: str, current_query: str) -> str:
        from google.genai import types

        user_prompt = (
            f"Original employee question:\n{original_query}\n\n"
            f"Current search query:\n{current_query}\n\n"
            "Rewrite the search query only."
        )
        try:
            response = self._client.models.generate_content(
                model=self._model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=REWRITE_SYSTEM_INSTRUCTION,
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_json_schema=REWRITE_JSON_SCHEMA,
                    http_options=types.HttpOptions(timeout=int(self._timeout_seconds * 1000)),
                ),
            )
        except Exception as exc:
            _logger.exception("Query rewrite failed")
            raise RuntimeError("Query rewrite failed") from exc

        raw = getattr(response, "text", "") or ""
        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        rewritten = str(json.loads(text).get("rewritten_query", ""))
        return sanitize_rewritten_query(original_query, rewritten)