"""Shared pytest fixtures."""

import json

import pytest

from app.auth.api_keys import clear_api_key_registry
from app.config import clear_settings_cache

_TEST_API_KEYS = {
    "keys": [
        {"id": "hr-test", "key": "hr_key", "team": "hr", "status": "active"},
        {"id": "finance-test", "key": "finance_key", "team": "finance", "status": "active"},
        {"id": "general-test", "key": "general_key", "team": "general", "status": "active"},
        {"id": "revoked-test", "key": "revoked_key", "team": "hr", "status": "revoked"},
    ]
}


@pytest.fixture(autouse=True)
def _reset_settings_env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Provide minimal valid configuration for each test."""
    monkeypatch.setenv("REFUSAL_MESSAGE", "I don't know")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("API_KEYS_JSON", json.dumps(_TEST_API_KEYS))
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))
    clear_settings_cache()
    clear_api_key_registry()
    from app.audit.logger import clear_audit_sink

    clear_audit_sink()
    yield
    clear_settings_cache()
    clear_api_key_registry()
    clear_audit_sink()