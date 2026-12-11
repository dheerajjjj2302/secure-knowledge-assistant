"""Structured logging setup shared across API, MCP, and workers (future phases)."""

import logging
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.config import Settings

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"

_SENSITIVE_SUBSTRINGS = ("api_key", "password", "secret", "token", "credential")


class RedactSecretsFilter(logging.Filter):
    """Best-effort redaction if sensitive key names appear in log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage().lower()
        if any(sub in message for sub in _SENSITIVE_SUBSTRINGS) and "=" in message:
            record.msg = "[redacted: possible secret in log message]"
            record.args = ()
        return True


def setup_logging(settings: "Settings | None" = None) -> None:
    """Configure root logging once. Safe to call multiple times (no duplicate handlers)."""
    from app.config import get_settings

    settings = settings or get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)

    if root.handlers:
        for handler in root.handlers:
            handler.setLevel(level)
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
    handler.addFilter(RedactSecretsFilter())
    root.addHandler(handler)

    logging.getLogger("uvicorn.access").setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)