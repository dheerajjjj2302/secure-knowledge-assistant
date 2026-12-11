"""Markdown section extraction."""

from __future__ import annotations

import re

from app.ingestion.models import DocumentSection, SubsectionInfo

_SECTION_NUMBER_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+")
_SUBSECTION_HEADING_RE = re.compile(r"^###\s+(.+)$", re.MULTILINE)


def parse_document_body(body: str) -> tuple[str | None, str, list[DocumentSection]]:
    """Return document H1 title, preamble, and level-2 sections."""
    lines = body.splitlines()
    idx = 0
    document_heading: str | None = None

    while idx < len(lines) and not lines[idx].strip():
        idx += 1

    if idx < len(lines) and lines[idx].startswith("# ") and not lines[idx].startswith("## "):
        document_heading = lines[idx][2:].strip()
        idx += 1

    remaining = "\n".join(lines[idx:]).strip()
    if not remaining:
        return document_heading, "", []

    parts = re.split(r"(?m)^##\s+", remaining)
    preamble = parts[0].strip()
    sections: list[DocumentSection] = []

    for part in parts[1:]:
        if not part.strip():
            continue
        section_lines = part.splitlines()
        section_title = section_lines[0].strip()
        section_content = "\n".join(section_lines[1:]).strip()
        sections.append(
            DocumentSection(
                section_title=section_title,
                section_number=_extract_number(section_title),
                content=section_content,
                subsections=_extract_subsections(section_content),
            )
        )

    return document_heading, preamble, sections


def _extract_subsections(content: str) -> list[SubsectionInfo]:
    subsections: list[SubsectionInfo] = []
    for match in _SUBSECTION_HEADING_RE.finditer(content):
        title = match.group(1).strip()
        subsections.append(
            SubsectionInfo(
                subsection_title=title,
                subsection_number=_extract_number(title),
            )
        )
    return subsections


def _extract_number(title: str) -> str | None:
    match = _SECTION_NUMBER_RE.match(title)
    if not match:
        return None
    return match.group(1)