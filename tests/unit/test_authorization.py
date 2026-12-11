"""API key resolution and team authorization tests."""

import pytest
from fastapi.testclient import TestClient

from app.auth.api_keys import clear_api_key_registry, get_principal
from app.auth.authorization import can_access, is_valid_document_team, is_valid_principal_team
from app.auth.errors import AuthenticationError
from app.config import clear_settings_cache
from app.main import create_app


@pytest.mark.parametrize(
    ("api_key", "expected_team"),
    [
        ("hr_key", "hr"),
        ("finance_key", "finance"),
        ("general_key", "general"),
    ],
)
def test_valid_keys_resolve_to_expected_team(api_key: str, expected_team: str) -> None:
    principal = get_principal(api_key)
    assert principal.team == expected_team
    assert principal.key_id


def test_invalid_key_is_rejected() -> None:
    with pytest.raises(AuthenticationError):
        get_principal("not-a-real-key")


def test_revoked_key_is_rejected() -> None:
    with pytest.raises(AuthenticationError):
        get_principal("revoked_key")


def test_empty_key_is_rejected() -> None:
    with pytest.raises(AuthenticationError):
        get_principal("")


def test_missing_api_key_header_returns_401() -> None:
    client = TestClient(create_app())
    response = client.get("/me")
    assert response.status_code == 401
    assert "detail" in response.json()
    assert "hr_key" not in response.text


def test_invalid_api_key_header_returns_401() -> None:
    client = TestClient(create_app())
    response = client.get("/me", headers={"X-API-Key": "invalid"})
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("principal_team", "doc_team", "allowed"),
    [
        ("hr", "hr", True),
        ("hr", "all", True),
        ("hr", "finance", False),
        ("finance", "finance", True),
        ("finance", "all", True),
        ("finance", "hr", False),
        ("general", "all", True),
        ("general", "hr", False),
        ("general", "finance", False),
        ("unknown", "all", False),
        ("hr", "unknown", False),
        ("", "all", False),
        ("admin", "hr", False),
    ],
)
def test_can_access_matrix(principal_team: str, doc_team: str, allowed: bool) -> None:
    assert can_access(principal_team, doc_team) is allowed


def test_is_valid_team_helpers() -> None:
    assert is_valid_principal_team("hr")
    assert not is_valid_principal_team("guest")
    assert is_valid_document_team("all")
    assert not is_valid_document_team("public")


def test_authenticated_me_endpoint_returns_team_only() -> None:
    client = TestClient(create_app())
    response = client.get("/me", headers={"X-API-Key": "finance_key"})
    assert response.status_code == 200
    assert response.json() == {"team": "finance"}
    assert "finance_key" not in response.text


def test_api_keys_json_overrides_yaml_file(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    yaml_path = tmp_path / "api_keys.yaml"
    yaml_path.write_text(
        "keys:\n  - id: yaml-only\n    key: yaml_secret\n    team: hr\n    status: active\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("API_KEYS_JSON", '{"keys":[{"id":"json","key":"json_secret","team":"general","status":"active"}]}')
    monkeypatch.setenv("API_KEYS_CONFIG", str(yaml_path))
    clear_settings_cache()
    clear_api_key_registry()

    principal = get_principal("json_secret")
    assert principal.team == "general"

    with pytest.raises(AuthenticationError):
        get_principal("yaml_secret")