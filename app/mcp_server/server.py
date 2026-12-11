"""MCP Streamable HTTP server entrypoint."""

from __future__ import annotations

import logging
from typing import Any

import anyio
from mcp.server.context import ServerRequestContext
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS, ErrorData
from starlette.applications import Starlette
from starlette.middleware import Middleware

from app.auth.context import get_principal_context, require_principal_context
from app.config import Settings, get_settings
from app.logging_config import setup_logging
from app.mcp_server.auth import ApiKeyAuthMiddleware
from app.mcp_server.tools import (
    FORBIDDEN_TOOL_ARGUMENT_KEYS,
    GetDocumentSectionInput,
    GetDocumentSectionOutput,
    ListSourcesOutput,
    SearchKnowledgeInput,
    SearchKnowledgeOutput,
    assert_no_identity_override,
    invoke_get_document_section,
    invoke_list_sources,
    invoke_search_knowledge,
)

_logger = logging.getLogger(__name__)

MCP_SERVER_NAME = "secure-knowledge-assistant"

SEARCH_TOOL_DESCRIPTION = (
    "Search the knowledge base for text snippets relevant to a natural-language query. "
    "Input: `query` (required) and optional `top_k` (1–20, default 5). "
    "Returns document titles, doc_id, section, version, team, date, and text snippets. "
    "Results are limited to documents the authenticated API key is allowed to access; "
    "never pass team or credentials in tool arguments."
)

GET_SECTION_TOOL_DESCRIPTION = (
    "Fetch the full text of one authorized document section by `doc_id` and `section_id` (slug). "
    "Returns section content and citation metadata on success. "
    "Missing and unauthorized documents share the same not-found response. "
    "Authorization is determined solely by the API key on the HTTP transport."
)

LIST_SOURCES_TOOL_DESCRIPTION = (
    "List searchable documents visible to the authenticated team. "
    "No arguments. Returns title, doc_id, team, date, and version for each source. "
    "Superseded documents are excluded. Results reflect server-side team policy only."
)


async def _reject_identity_spoofing_middleware(
    ctx: ServerRequestContext[Any, Any],
    call_next,
):
    if ctx.method == "tools/call" and isinstance(ctx.params, dict):
        arguments = ctx.params.get("arguments")
        if isinstance(arguments, dict):
            forbidden = FORBIDDEN_TOOL_ARGUMENT_KEYS.intersection(arguments)
            if forbidden:
                raise MCPError.from_error_data(
                    ErrorData(code=INVALID_PARAMS, message="Unsupported tool arguments")
                )
    return await call_next(ctx)


async def _require_principal_middleware(
    ctx: ServerRequestContext[Any, Any],
    call_next,
):
    """Ensure a principal is bound before tool execution (in-process tests may set context manually)."""
    if ctx.method == "tools/call" and get_principal_context() is None:
        raise ToolError("Authentication required")
    return await call_next(ctx)


def create_mcp_server() -> MCPServer:
    """Build the MCPServer with the three assessment tools registered."""
    server = MCPServer(
        name=MCP_SERVER_NAME,
        instructions=(
            "Secure Knowledge Assistant MCP tools. All results are scoped to the "
            "caller's API key; never supply team, role, or credentials in tool arguments."
        ),
        middleware=[_reject_identity_spoofing_middleware, _require_principal_middleware],
    )

    @server.tool(
        name="search_knowledge",
        description=SEARCH_TOOL_DESCRIPTION,
        structured_output=True,
    )
    def search_knowledge_tool(query: str, top_k: int = 5) -> SearchKnowledgeOutput:
        require_principal_context()
        payload = SearchKnowledgeInput(query=query, top_k=top_k)
        return invoke_search_knowledge(payload)

    @server.tool(
        name="get_document_section",
        description=GET_SECTION_TOOL_DESCRIPTION,
        structured_output=True,
    )
    def get_document_section_tool(doc_id: str, section_id: str) -> GetDocumentSectionOutput:
        require_principal_context()
        payload = GetDocumentSectionInput(doc_id=doc_id, section_id=section_id)
        return invoke_get_document_section(payload)

    @server.tool(
        name="list_sources",
        description=LIST_SOURCES_TOOL_DESCRIPTION,
        structured_output=True,
    )
    def list_sources_tool() -> ListSourcesOutput:
        require_principal_context()
        return invoke_list_sources()

    return server


def create_http_application(
    *,
    settings: Settings | None = None,
    stateless_http: bool | None = None,
    json_response: bool | None = None,
) -> Starlette:
    """
    Starlette ASGI app: API-key middleware + Streamable HTTP MCP endpoint.

    Default URL path: ``/mcp`` (see ``MCP_HTTP_PATH``).
    """
    settings = settings or get_settings()
    mcp = create_mcp_server()
    app = mcp.streamable_http_app(
        streamable_http_path=settings.mcp_http_path,
        json_response=json_response if json_response is not None else settings.mcp_json_response,
        stateless_http=stateless_http if stateless_http is not None else settings.mcp_stateless_http,
        host=settings.mcp_host,
    )
    app.user_middleware.insert(0, Middleware(ApiKeyAuthMiddleware))
    app.middleware_stack = app.build_middleware_stack()
    return app


async def serve_mcp_server(settings: Settings | None = None) -> None:
    """Run the MCP server with uvicorn."""
    import uvicorn

    settings = settings or get_settings()
    setup_logging(settings)
    app = create_http_application(settings=settings)
    config = uvicorn.Config(
        app,
        host=settings.mcp_host,
        port=settings.mcp_port,
        log_level=settings.log_level.lower(),
    )
    server = uvicorn.Server(config)
    await server.serve()


def main() -> None:
    setup_logging()
    anyio.run(serve_mcp_server)


if __name__ == "__main__":
    main()