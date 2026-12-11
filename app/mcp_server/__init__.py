"""MCP server integration (Phase 11).

Audit ownership:
- HTTP transport authentication failures are recorded once here as ``mcp_transport`` /
  ``auth_denied``.
- Successful and failed knowledge operations are audited by the shared Phase 6/7 services
  (``search_knowledge``, ``get_document_section``, ``list_sources``). MCP tool handlers do
  not emit duplicate audit events for those paths.
"""

from app.mcp_server.server import create_http_application, create_mcp_server

__all__ = ["create_http_application", "create_mcp_server"]