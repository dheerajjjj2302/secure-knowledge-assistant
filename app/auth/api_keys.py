"""API key loading and principal resolution."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from app.auth.errors import AuthenticationError
from app.auth.models import KeyStatus, Principal, PrincipalTeam
from app.config import Settings, get_settings

KeyStatusValue = Literal["active", "revoked"]


@dataclass(frozen=True, slots=True)
class _KeyRecord:
    key_id: str
    secret: str
    team: PrincipalTeam
    status: KeyStatusValue


_registry: ApiKeyRegistry | None = None


class ApiKeyRegistry:
    """In-memory API key registry built from YAML or JSON configuration."""

    def __init__(self, records: list[_KeyRecord]) -> None:
        self._by_secret: dict[str, _KeyRecord] = {r.secret: r for r in records}

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> ApiKeyRegistry:
        settings = settings or get_settings()
        raw = _load_raw_key_config(settings)
        records = [_parse_key_entry(entry) for entry in raw.get("keys", [])]
        if not records:
            raise ValueError("API key configuration must define at least one key")
        return cls(records)

    def resolve(self, api_key: str | None) -> Principal:
        if not api_key or not api_key.strip():
            raise AuthenticationError("Authentication required")

        record = self._by_secret.get(api_key)
        if record is None:
            raise AuthenticationError("Invalid or revoked API key")
        if record.status != "active":
            raise AuthenticationError("Invalid or revoked API key")

        return Principal(team=record.team, key_id=record.key_id)


def get_api_key_registry() -> ApiKeyRegistry:
    global _registry
    if _registry is None:
        _registry = ApiKeyRegistry.from_settings()
    return _registry


def clear_api_key_registry() -> None:
    """Reset cached registry (for tests and config reload)."""
    global _registry
    _registry = None


def get_principal(api_key: str | None) -> Principal:
    """Resolve a valid API key to a :class:`Principal`."""
    return get_api_key_registry().resolve(api_key)


def _load_raw_key_config(settings: Settings) -> dict[str, Any]:
    if settings.api_keys_json:
        data = json.loads(settings.api_keys_json)
        if not isinstance(data, dict):
            raise ValueError("API_KEYS_JSON must be a JSON object")
        return data

    path = settings.api_keys_config
    if path is None or not path.exists():
        raise ValueError(
            "API key configuration missing: set API_KEYS_JSON or API_KEYS_CONFIG to a valid file"
        )

    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        loaded = yaml.safe_load(text)
    elif path.suffix.lower() == ".json":
        loaded = json.loads(text)
    else:
        raise ValueError(f"Unsupported API key config format: {path}")

    if not isinstance(loaded, dict):
        raise ValueError("API key configuration root must be an object")
    return loaded


def _parse_key_entry(entry: dict[str, Any]) -> _KeyRecord:
    try:
        key_id = str(entry["id"])
        secret = str(entry["key"])
        team = str(entry["team"])
        status = str(entry.get("status", "active"))
    except (KeyError, TypeError) as exc:
        raise ValueError("Each API key entry requires id, key, and team") from exc

    if team not in ("hr", "finance", "general"):
        raise ValueError(f"Invalid team for key {key_id!r}: {team!r}")
    if status not in ("active", "revoked"):
        raise ValueError(f"Invalid status for key {key_id!r}: {status!r}")

    return _KeyRecord(
        key_id=key_id,
        secret=secret,
        team=team,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
    )