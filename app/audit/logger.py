"""Framework-agnostic audit logging service."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Literal

from app.audit.sanitize import sanitize_query, sanitize_team
from app.audit.storage import AuditSink, JsonLinesAuditSink
from app.config import Settings, get_settings

Outcome = Literal[
    "success",
    "failed",
    "denied",
    "auth_denied",
    "not_found",
    "error",
]

_audit_logger = logging.getLogger("app.audit")
_sink: AuditSink | None = None


def get_audit_sink(settings: Settings | None = None) -> AuditSink:
    global _sink
    if _sink is None:
        settings = settings or get_settings()
        _sink = JsonLinesAuditSink(settings.audit_log_path)
    return _sink


def clear_audit_sink() -> None:
    """Reset cached sink (for tests)."""
    global _sink
    _sink = None


def set_audit_sink(sink: AuditSink) -> None:
    """Inject a custom sink (for tests)."""
    global _sink
    _sink = sink


def record_audit_event(
    team: str | None,
    tool: str,
    query: str | None,
    outcome: Outcome | str,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """
    Record one audit event to JSONL storage and the audit application logger.

    Never pass API keys, headers, retrieved document text, or LLM prompts as ``query``.
    """
    event: dict[str, Any] = {
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "team": sanitize_team(team),
        "tool": _sanitize_tool(tool),
        "query": sanitize_query(query),
        "outcome": outcome,
    }

    sink = get_audit_sink(settings)
    try:
        sink.append(event)
    except OSError as exc:
        _audit_logger.error(
            "Failed to persist audit event to storage: %s",
            exc,
            extra={"audit_event": event},
        )
        _audit_logger.info("audit_event_fallback %s", _json_line(event))
    else:
        _audit_logger.info("audit_event %s", _json_line(event))

    return event


def _json_line(event: dict[str, Any]) -> str:
    import json

    return json.dumps(event, ensure_ascii=False, separators=(",", ":"))


def _sanitize_tool(tool: str) -> str:
    cleaned = sanitize_query(tool) or "unknown"
    return cleaned[:200]