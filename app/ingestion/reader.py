"""Filesystem discovery and Markdown loading."""

from __future__ import annotations

from pathlib import Path

from app.ingestion.models import EXCLUDED_KNOWLEDGE_FILENAMES


def discover_markdown_files(source_directory: Path) -> list[Path]:
    root = source_directory.resolve()
    if not root.is_dir():
        raise ValueError(f"Knowledge-base directory does not exist: {root}")

    files = sorted(root.glob("*.md"))
    return [path for path in files if path.is_file()]


def is_excluded_file(path: Path) -> bool:
    return path.name in EXCLUDED_KNOWLEDGE_FILENAMES


def read_markdown_file(path: Path, source_directory: Path) -> str:
    root = source_directory.resolve()
    resolved = path.resolve()
    if root not in resolved.parents and resolved != root:
        raise ValueError(f"File {path} is outside configured knowledge-base directory")
    return resolved.read_text(encoding="utf-8")