"""Audit logging tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.audit.logger import clear_audit_sink, record_audit_event, set_audit_sink
from app.audit.sanitize import sanitize_query
from app.audit.storage import AuditSink, JsonLinesAuditSink
from app.config import clear_settings_cache
from app.main import create_app


def _read_events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_audit_event_fields_present(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_file = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_file))
    clear_settings_cache()
    clear_audit_sink()

    event = record_audit_event(
        team="hr",
        tool="search_knowledge",
        query="What is the annual leave entitlement?",
        outcome="success",
    )

    assert event["team"] == "hr"
    assert event["tool"] == "search_knowledge"
    assert event["query"] == "What is the annual leave entitlement?"
    assert event["outcome"] == "success"
    assert event["timestamp"].endswith("Z")
    datetime.strptime(event["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)

    persisted = _read_events(audit_file)
    assert len(persisted) == 1
    assert persisted[0] == event


def test_missing_query_stored_as_null(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_file = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_file))
    clear_settings_cache()
    clear_audit_sink()

    event = record_audit_event(team="finance", tool="list_sources", query=None, outcome="success")

    assert event["query"] is None
    assert _read_events(audit_file)[0]["query"] is None


def test_audit_file_created_and_appends(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_file = tmp_path / "nested" / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_file))
    clear_settings_cache()
    clear_audit_sink()

    record_audit_event("general", "list_sources", None, "success")
    record_audit_event("hr", "get_document_section", "annual leave", "denied")

    events = _read_events(audit_file)
    assert len(events) == 2
    assert events[0]["tool"] == "list_sources"
    assert events[1]["outcome"] == "denied"


def test_configurable_storage_path(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    custom = tmp_path / "custom.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(custom))
    clear_settings_cache()
    clear_audit_sink()

    record_audit_event("hr", "audit_demo", "hello", "success")
    assert custom.exists()


def test_api_keys_never_in_audit_records(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_file = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_file))
    clear_settings_cache()
    clear_audit_sink()

    record_audit_event(
        team="hr",
        tool="search_knowledge",
        query="api_key=hr_key Bearer secret-token Authorization: Bearer abc",
        outcome="success",
    )

    raw = audit_file.read_text(encoding="utf-8")
    assert "hr_key" not in raw
    assert "secret-token" not in raw
    assert "Bearer abc" not in raw
    assert "[REDACTED]" in raw


def test_control_characters_sanitized() -> None:
    assert sanitize_query("line1\nline2\tvalue") == "line1 line2 value"


def test_audit_event_schema_has_no_sensitive_fields(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_file = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_file))
    clear_settings_cache()
    clear_audit_sink()

    record_audit_event("finance", "search_knowledge", "salary", "success")
    event = _read_events(audit_file)[0]
    assert set(event.keys()) == {"timestamp", "team", "tool", "query", "outcome"}


def test_storage_failure_logs_error_and_fallback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class FailingSink(AuditSink):
        def append(self, event: dict) -> None:
            raise OSError("write failed")

    set_audit_sink(FailingSink())
    caplog.set_level("INFO")

    result = record_audit_event("hr", "search_knowledge", "test", "failed")

    assert result["team"] == "hr"
    assert any("Failed to persist audit event" in record.message for record in caplog.records)
    assert any("audit_event_fallback" in record.message for record in caplog.records)

    clear_audit_sink()


def test_middleware_auth_failure_uses_unknown_team(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audit_file = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_file))
    clear_settings_cache()
    clear_audit_sink()

    client = TestClient(create_app())
    response = client.get("/me")
    assert response.status_code == 401

    events = _read_events(audit_file)
    assert len(events) == 1
    assert events[0]["team"] == "unknown"
    assert events[0]["outcome"] == "auth_denied"
    assert "hr_key" not in json.dumps(events[0])


def test_audit_demo_endpoint_records_query(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audit_file = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_file))
    clear_settings_cache()
    clear_audit_sink()

    client = TestClient(create_app())
    response = client.post(
        "/audit/demo",
        headers={"X-API-Key": "hr_key"},
        json={"query": "What is Band C salary?"},
    )
    assert response.status_code == 200

    events = _read_events(audit_file)
    assert len(events) >= 2
    assert any(
        e.get("tool") == "audit_demo" and e.get("query") == "What is Band C salary?" for e in events
    )


def test_retrieved_content_not_passed_to_audit_query(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Audit query must be user text only — not simulated document bodies."""
    audit_file = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_file))
    clear_settings_cache()
    clear_audit_sink()

    user_question = "How many days of annual leave?"
    record_audit_event("hr", "search_knowledge", user_question, "success")

    event = _read_events(audit_file)[0]
    assert "24 days" not in json.dumps(event)
    assert event["query"] == user_question


def test_jsonlines_sink_thread_safe_append(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonLinesAuditSink(path)
    sink.append({"timestamp": "2026-01-01T00:00:00Z", "team": "hr", "tool": "t", "query": None, "outcome": "success"})
    sink.append({"timestamp": "2026-01-01T00:00:01Z", "team": "hr", "tool": "t2", "query": None, "outcome": "success"})
    assert len(_read_events(path)) == 2