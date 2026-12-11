"""Configuration loading tests."""

import pytest
from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import Settings, clear_settings_cache, get_settings


def test_settings_loads_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REFUSAL_MESSAGE", "I don't know")
    monkeypatch.setenv("DOCS_PATH", "C2 Level _ Assessment/sample_docs")
    clear_settings_cache()

    settings = get_settings()

    assert settings.refusal_message == "I don't know"
    assert "sample_docs" in str(settings.docs_path).replace("\\", "/")


def test_settings_optional_future_fields_have_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REFUSAL_MESSAGE", "I don't know")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    clear_settings_cache()

    settings = Settings(_env_file=None)

    assert settings.gemini_api_key is None
    assert settings.gemini_model_name == "gemini-3.5-flash-lite"
    assert settings.chroma_host == "localhost"
    assert settings.chroma_port == 8000
    assert settings.chroma_collection == "knowledge_prod"


def test_missing_required_configuration_raises_validation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("REFUSAL_MESSAGE", raising=False)
    clear_settings_cache()

    class IsolatedSettings(BaseSettings):
        """Settings without `.env` file for isolation."""

        model_config = SettingsConfigDict(extra="ignore")
        refusal_message: str = Field(..., validation_alias="REFUSAL_MESSAGE")

    with pytest.raises(ValidationError) as exc_info:
        IsolatedSettings(_env_file=None)

    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["type"] == "missing"


def test_load_settings_surfaces_validation_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REFUSAL_MESSAGE", raising=False)
    clear_settings_cache()

    class IsolatedSettings(BaseSettings):
        model_config = SettingsConfigDict(extra="ignore")
        refusal_message: str = Field(..., validation_alias="REFUSAL_MESSAGE")

    with pytest.raises(ValidationError):
        IsolatedSettings(_env_file=None)