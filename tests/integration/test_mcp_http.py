"""Streamable HTTP MCP integration test (in-process ASGI transport)."""

from __future__ import annotations

from pathlib import Path

import anyio
import httpx2 as httpx
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.config import Settings
from app.documents.catalog import KnowledgeCatalog, clear_knowledge_catalog_cache
from app.mcp_server.server import create_http_application

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DOCS = PROJECT_ROOT / "C2 Level _ Assessment" / "sample_docs"


@pytest.fixture
def catalog(monkeypatch: pytest.MonkeyPatch) -> KnowledgeCatalog:
    monkeypatch.setenv("DOCS_PATH", str(SAMPLE_DOCS))
    from app.config import clear_settings_cache

    clear_settings_cache()
    clear_knowledge_catalog_cache()
    return KnowledgeCatalog.load(SAMPLE_DOCS)


def test_streamable_http_list_sources_with_api_key(catalog: KnowledgeCatalog) -> None:
    async def _run() -> None:
        settings = Settings(refusal_message="I don't know", _env_file=None)
        app = create_http_application(settings=settings, stateless_http=True, json_response=True)
        headers = {"X-API-Key": "general_key"}
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://127.0.0.1:8081",
                headers=headers,
            ) as http_client:
                async with Client(
                    streamable_http_client("http://127.0.0.1:8081/mcp", http_client=http_client)
                ) as client:
                    tools = await client.list_tools()
                    tool_names = {item.name for item in tools.tools}
                    assert tool_names == {
                        "search_knowledge",
                        "get_document_section",
                        "list_sources",
                    }

                    result = await client.call_tool("list_sources", {})
                    assert result.is_error is False
                    payload = result.structured_content
                    assert payload is not None
                    assert payload["total"] == 5
                    assert payload["outcome"] == "success"

    anyio.run(_run)