"""YAML frontmatter parsing and metadata validation."""

from __future__ import annotations

from datetime import date
from typing import Any

import yaml
from pydantic import ValidationError

from app.ingestion.models import DocumentMetadata, DocumentTeam

_REQUIRED_KEYS = frozenset({"title", "doc_id", "team", "date", "version", "status"})
_ALLOWED_TEAMS = frozenset({"hr", "finance", "all"})


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        raise ValueError("Document missing YAML frontmatter delimiter")

    lines = text.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        raise ValueError("Malformed frontmatter opening delimiter")

    end_index = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_index = idx
            break
    if end_index is None:
        raise ValueError("Malformed frontmatter closing delimiter")

    yaml_text = "\n".join(lines[1:end_index])
    body = "\n".join(lines[end_index + 1 :]).strip()
    raw = yaml.safe_load(yaml_text)
    if not isinstance(raw, dict):
        raise ValueError("Frontmatter must be a YAML mapping")

    return raw, body


def parse_metadata(raw: dict[str, Any]) -> DocumentMetadata:
    missing = _REQUIRED_KEYS - set(raw.keys())
    if missing:
        missing_list = ", ".join(sorted(missing))
        raise ValueError(f"Missing required frontmatter fields: {missing_list}")

    team = str(raw["team"]).strip()
    if team not in _ALLOWED_TEAMS:
        raise ValueError(f"Invalid team value {team!r}; expected one of hr, finance, all")

    parsed_date = _parse_date(raw["date"])

    extras = {
        key: value
        for key, value in raw.items()
        if key not in _REQUIRED_KEYS
    }

    try:
        return DocumentMetadata(
            title=str(raw["title"]).strip(),
            doc_id=str(raw["doc_id"]).strip(),
            team=team,  # type: ignore[arg-type]
            date=parsed_date,
            version=str(raw["version"]).strip(),
            status=str(raw["status"]).strip(),
            extras=extras,
        )
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc


def _parse_date(value: Any) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value.strip())
    raise ValueError(f"Invalid date value: {value!r}")