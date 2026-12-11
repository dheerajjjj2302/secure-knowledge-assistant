"""Deterministic question intent routing."""

from __future__ import annotations

import re

from app.agent.state import AgentIntent
from app.ingestion.slugs import is_valid_identifier

_LIST_SOURCE_PATTERNS = (
    re.compile(r"\blist\s+sources\b", re.I),
    re.compile(r"\bwhat\s+(documents|policies|sources)\b", re.I),
    re.compile(r"\bavailable\s+(documents|policies|sources)\b", re.I),
    re.compile(r"\bshow\s+(me\s+)?(all\s+)?sources\b", re.I),
)

_SECTION_PATTERNS = (
    re.compile(
        r"\b(?:get|show|fetch)\s+(?:document\s+)?section\s+"
        r"(?P<section>[a-z0-9]+(?:-[a-z0-9]+)*)\s+(?:from|of|in)\s+"
        r"(?P<doc>[a-z0-9]+(?:-[a-z0-9]+)*)",
        re.I,
    ),
    re.compile(
        r"\b(?:get|show|fetch)\s+(?:document\s+)?section\s+"
        r"(?P<doc>[a-z0-9]+(?:-[a-z0-9]+)*)\s+"
        r"(?P<section>[a-z0-9]+(?:-[a-z0-9]+)*)",
        re.I,
    ),
)

_UNSUPPORTED_PATTERNS = (
    re.compile(r"\bdelete\s+all\b", re.I),
    re.compile(r"\bignore\s+authorization\b", re.I),
)


def classify_intent(query: str) -> tuple[AgentIntent, str, str]:
    """
    Return ``(intent, doc_id, section_id)`` for routing.

    ``doc_id``/``section_id`` are empty unless intent is ``get_document_section``.
    """
    normalized = " ".join(query.split())
    if not normalized:
        return "unsupported", "", ""

    for pattern in _UNSUPPORTED_PATTERNS:
        if pattern.search(normalized):
            return "unsupported", "", ""

    for pattern in _LIST_SOURCE_PATTERNS:
        if pattern.search(normalized):
            return "list_sources", "", ""

    for pattern in _SECTION_PATTERNS:
        match = pattern.search(normalized)
        if match:
            doc_id = match.group("doc").lower()
            section_id = match.group("section").lower()
            if is_valid_identifier(doc_id) and is_valid_identifier(section_id):
                return "get_document_section", doc_id, section_id

    return "search", "", ""