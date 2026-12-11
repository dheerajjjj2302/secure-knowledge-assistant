"""MCP server tools, auth, and audit tests."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from unittest.mock import patch

import anyio
import httpx2 as httpx
import pytest
from mcp import Client
from mcp.shared.exceptions import MCPError

from app.auth.context import set_principal
from app.auth.models import Principal
from app.audit.logger import clear_audit_sink, set_audit_sink
from app.config import Settings
from app.documents.catalog import KnowledgeCatalog, clear_knowledge_catalog_cache
from app.embeddings.service import EmbeddingService
from app.ingestion.models import DocumentChunk
from app.mcp_server.auth import MCP_TRANSPORT_AUDIT_TOOL
from app.mcp_server.server import create_http_application, create_mcp_server
from app.mcp_server.tools import (
    GetDocumentSectionInput,
    SearchKnowledgeInput,
    invoke_get_document_section,
    invoke_list_sources,
    invoke_search_knowledge,
)
from app.retrieval.reranker import RerankerService
from app.vectorstore.repository import VectorStoreRepository
from tests.support.chroma_fake import FakeClient
from tests.unit.test_document_access import SAMPLE_DOCS, _MemoryAuditSink, _not_found_payload


@pytest.fixture
def catalog() -> KnowledgeCatalog:
    clear_knowledge_catalog_cache()
    return KnowledgeCatalog.load(SAMPLE_DOCS)


@pytest.fixture
def audit_sink() -> _MemoryAuditSink:
    clear_audit_sink()
    sink = _MemoryAuditSink()
    set_audit_sink(sink)
    return sink


class _FakeEmbedModel:
    def encode(self, sentences, *, normalize_embeddings=True, batch_size=None, show_progress_bar=False):
        return [[1.0, 0.0, 0.0] for _ in sentences]


def _settings() -> Settings:
    return Settings(
        refusal_message="I don't know",
        retrieval_candidate_top_k=20,
        retrieval_final_top_k=5,
        reranker_enabled=False,
        chroma_collection="knowledge_test",
        _env_file=None,
    )


def _chunk(chunk_id: str, *, doc_id: str, team: str, content: str) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        chunk_index=0,
        doc_id=doc_id,
        title=f"Title {doc_id}",
        team=team,  # type: ignore[arg-type]
        date=date(2026, 1, 1),
        version="1.0",
        status="current",  # type: ignore[arg-type]
        section_title="Section",
        content=content,
        source_filename=f"{doc_id}.md",
    )


def _repo_with_chunks() -> VectorStoreRepository:
    settings = _settings()
    client = FakeClient()
    repo = VectorStoreRepository(client, settings.chroma_collection)
    repo.upsert_chunks(
        [_chunk("hr::1", doc_id="hr-salary", team="hr", content="salary bands confidential")],
        [[1.0, 0.0, 0.0]],
    )
    repo.upsert_chunks(
        [_chunk("fin::1", doc_id="finance-expense", team="finance", content="expense reimbursement")],
        [[0.9, 0.1, 0.0]],
    )
    repo.upsert_chunks(
        [_chunk("all::1", doc_id="handbook", team="all", content="employee handbook holidays")],
        [[0.8, 0.2, 0.0]],
    )
    return repo


def test_mcp_server_registers_exactly_three_tools() -> None:
    async def _run() -> None:
        server = create_mcp_server()
        tools = await server.list_tools()
        names = {tool.name for tool in tools}
        assert names == {"search_knowledge", "get_document_section", "list_sources"}

    anyio.run(_run)


def test_search_knowledge_returns_authorized_snippets(audit_sink: _MemoryAuditSink) -> None:
    settings = _settings()
    repo = _repo_with_chunks()
    embed = EmbeddingService(settings.embedding_model_name, batch_size=8, model=_FakeEmbedModel())
    principal = Principal(team="hr", key_id="hr")

    result = invoke_search_knowledge(
        SearchKnowledgeInput(query="salary bands", top_k=3),
        principal=principal,
        settings=settings,
        embedding_service=embed,
        repository=repo,
        reranker=RerankerService(settings.reranker_model_name, enabled=False),
    )

    assert result.outcome == "success"
    assert result.results
    assert all(hit.team in ("hr", "all") for hit in result.results)
    assert all(hit.doc_id != "finance-expense" for hit in result.results)
    assert audit_sink.events[-1]["tool"] == "search_knowledge"
    assert "hr_key" not in json.dumps(audit_sink.events)


def test_finance_principal_cannot_read_hr_section(catalog: KnowledgeCatalog) -> None:
    finance = Principal(team="finance", key_id="finance")
    payload = GetDocumentSectionInput(doc_id="hr-salary-bands", section_id="band-structure")
    forbidden = invoke_get_document_section(payload, principal=finance, catalog=catalog)
    missing = invoke_get_document_section(
        GetDocumentSectionInput(doc_id="fabricated-document-id", section_id="band-structure"),
        principal=finance,
        catalog=catalog,
    )
    assert forbidden.model_dump() == missing.model_dump()
    assert forbidden.status_code == 404


def test_hr_principal_cannot_read_finance_only_section(catalog: KnowledgeCatalog) -> None:
    hr = Principal(team="hr", key_id="hr")
    result = invoke_get_document_section(
        GetDocumentSectionInput(doc_id="finance-expense-policy", section_id="meal-allowance"),
        principal=hr,
        catalog=catalog,
    )
    assert result.status_code == 404
    assert result.message == _not_found_payload()["message"]


def test_general_principal_list_sources_count(catalog: KnowledgeCatalog) -> None:
    result = invoke_list_sources(principal=Principal(team="general", key_id="g"), catalog=catalog)
    assert result.outcome == "success"
    assert result.total == 5


def test_finance_and_hr_list_sources_counts(catalog: KnowledgeCatalog) -> None:
    finance = invoke_list_sources(principal=Principal(team="finance", key_id="f"), catalog=catalog)
    hr = invoke_list_sources(principal=Principal(team="hr", key_id="h"), catalog=catalog)
    assert finance.total == 8
    assert hr.total == 8


def test_get_document_section_returns_authorized_content(catalog: KnowledgeCatalog) -> None:
    result = invoke_get_document_section(
        GetDocumentSectionInput(doc_id="hr-salary-bands", section_id="band-structure"),
        principal=Principal(team="hr", key_id="hr"),
        catalog=catalog,
    )
    assert result.status_code == 200
    assert result.section is not None
    assert "Band" in (result.section.get("content") or "")


def test_mcp_tool_internal_failure_does_not_expose_traceback(audit_sink: _MemoryAuditSink) -> None:
    async def _run() -> None:
        server = create_mcp_server()

        def _boom(**_kwargs):
            raise RuntimeError("secret internal detail")

        set_principal(Principal(team="hr", key_id="hr"))
        try:
            async with Client(server) as client:
                with patch("app.mcp_server.tools.search_knowledge", _boom):
                    result = await client.call_tool(
                        "search_knowledge",
                        {"query": "annual leave", "top_k": 3},
                    )
        finally:
            set_principal(None)

        assert result.is_error is True
        serialized = str(result.content)
        assert "secret internal detail" not in serialized
        assert "Traceback" not in serialized

    anyio.run(_run)


def test_mcp_rejects_team_override_in_tool_arguments() -> None:
    async def _run() -> None:
        server = create_mcp_server()
        set_principal(Principal(team="finance", key_id="finance"))
        try:
            async with Client(server) as client:
                with pytest.raises(MCPError, match="Unsupported tool arguments"):
                    await client.call_tool(
                        "search_knowledge",
                        {"query": "leave policy", "top_k": 3, "team": "hr"},
                    )
        finally:
            set_principal(None)

    anyio.run(_run)


def test_mcp_audit_excludes_api_keys_and_document_bodies(
    catalog: KnowledgeCatalog,
    audit_sink: _MemoryAuditSink,
) -> None:
    principal = Principal(team="hr", key_id="hr")
    invoke_get_document_section(
        GetDocumentSectionInput(doc_id="hr-salary-bands", section_id="band-structure"),
        principal=principal,
        catalog=catalog,
    )
    blob = json.dumps(audit_sink.events)
    assert "hr_key" not in blob
    assert "finance_key" not in blob
    assert "Band | Typical level" not in blob


def test_http_missing_api_key_rejected(audit_sink: _MemoryAuditSink) -> None:
    async def _run() -> None:
        app = create_http_application(
            settings=Settings(refusal_message="I don't know", _env_file=None),
            stateless_http=True,
            json_response=True,
        )
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                response = await client.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                )
                assert response.status_code == 401
        assert audit_sink.events[-1]["tool"] == MCP_TRANSPORT_AUDIT_TOOL
        assert audit_sink.events[-1]["outcome"] == "auth_denied"

    anyio.run(_run)


def test_http_invalid_api_key_rejected(audit_sink: _MemoryAuditSink) -> None:
    async def _run() -> None:
        app = create_http_application(
            settings=Settings(refusal_message="I don't know", _env_file=None),
            stateless_http=True,
            json_response=True,
        )
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            headers = {"X-API-Key": "not-a-real-key"}
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
                headers=headers,
            ) as client:
                response = await client.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                )
                assert response.status_code == 401
        assert audit_sink.events[-1]["outcome"] == "auth_denied"

    anyio.run(_run)