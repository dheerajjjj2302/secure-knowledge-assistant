"""One-time query rewriting abstraction."""

from __future__ import annotations

import json
import logging
import re
from typing import Protocol

from app.agent.prompts import REWRITE_JSON_SCHEMA, REWRITE_SYSTEM_INSTRUCTION
from app.llm.ollama_client import OllamaClient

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


class OllamaQueryRewriter:
    """One-shot search-query rewriter backed by a local Ollama model."""

    def __init__(self, client: OllamaClient) -> None:
        self._client = client

    def rewrite(self, *, original_query: str, current_query: str) -> str:
        user_prompt = (
            f"Original employee question:\n{original_query}\n\n"
            f"Current search query:\n{current_query}\n\n"
            "Rewrite the search query only."
        )
        try:
            raw = self._client.complete(
                system=REWRITE_SYSTEM_INSTRUCTION,
                user=user_prompt,
                schema=REWRITE_JSON_SCHEMA,
                temperature=0.2,
            )
        except Exception as exc:
            _logger.exception("Query rewrite failed")
            raise RuntimeError("Query rewrite failed") from exc

        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        rewritten = str(json.loads(text).get("rewritten_query", ""))
        return sanitize_rewritten_query(original_query, rewritten)