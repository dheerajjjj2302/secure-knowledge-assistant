"""ChromaDB HTTP client factory."""

from __future__ import annotations

import chromadb
from chromadb.api import ClientAPI

from app.config import Settings, get_settings


def create_chroma_client(settings: Settings | None = None) -> ClientAPI:
    settings = settings or get_settings()
    return chromadb.HttpClient(
        host=settings.chroma_host,
        port=settings.chroma_port,
    )