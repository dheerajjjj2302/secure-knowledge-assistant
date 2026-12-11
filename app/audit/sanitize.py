"""Sanitize user-provided text before audit persistence."""

from __future__ import annotations

import re

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]")
_WHITESPACE_RE = re.compile(r"\s+")

_CREDENTIAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:api[_-]?key|x-api-key)\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bauthorization\s*:\s*bearer\s+\S+"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-+/=]+\b"),
    re.compile(r"(?i)\b(?:sk|gk|pk)[-_][A-Za-z0-9]{16,}\b"),
    re.compile(r"\b(?:hr_key|finance_key|general_key|revoked_key)\b"),
)


def sanitize_query(query: str | None) -> str | None:
    """Normalize query text and redact obvious credential patterns."""
    if query is None:
        return None

    cleaned = _CONTROL_CHAR_RE.sub(" ", query)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    if not cleaned:
        return None

    for pattern in _CREDENTIAL_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)

    return cleaned


def sanitize_team(team: str | None) -> str:
    if not team or not team.strip():
        return "unknown"
    cleaned = _CONTROL_CHAR_RE.sub("", team.strip())
    return cleaned or "unknown"