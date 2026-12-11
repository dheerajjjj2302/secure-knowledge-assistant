"""Audit event persistence backends."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from threading import Lock
from typing import Any


class AuditSink(ABC):
    @abstractmethod
    def append(self, event: dict[str, Any]) -> None:
        """Persist one audit event."""


class JsonLinesAuditSink(AuditSink):
    """Append-only JSON Lines audit storage."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()

    @property
    def path(self) -> Path:
        return self._path

    def append(self, event: dict[str, Any]) -> None:
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.write("\n")