"""Stable slug identifiers for documents and sections."""

from __future__ import annotations

import re

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_IDENTIFIER_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def slugify(value: str) -> str:
    """Convert a heading title to a URL-safe section identifier."""
    slug = _SLUG_RE.sub("-", value.strip().lower()).strip("-")
    return slug or "section"


def is_valid_identifier(value: str) -> bool:
    """Return True if ``value`` matches the catalog ``doc_id`` / ``section_id`` format."""
    return bool(value and _IDENTIFIER_RE.fullmatch(value))