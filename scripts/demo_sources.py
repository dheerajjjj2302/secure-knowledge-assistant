"""Print team source counts and section status codes from the live MCP server.

Section bodies are not printed.
"""

from __future__ import annotations

import anyio
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

URL = "http://127.0.0.1:8081/mcp"


async def _call(api_key: str, tool: str, arguments: dict[str, object]) -> dict[str, object]:
    http_client = create_mcp_http_client()
    http_client.headers["X-API-Key"] = api_key
    async with http_client:
        async with Client(streamable_http_client(URL, http_client=http_client)) as client:
            result = await client.call_tool(tool, arguments)
    payload = result.structured_content or {}
    return payload if isinstance(payload, dict) else {}


async def main() -> None:
    for api_key in ("general_key", "finance_key", "hr_key"):
        listed = await _call(api_key, "list_sources", {})
        print(f"{api_key}: {listed.get('total')} sources")

    hidden = await _call(
        "finance_key",
        "get_document_section",
        {"doc_id": "hr-salary-bands", "section_id": "band-structure"},
    )
    missing = await _call(
        "finance_key",
        "get_document_section",
        {"doc_id": "does-not-exist", "section_id": "missing"},
    )
    print(f"finance salary section status: {hidden.get('status_code')}")
    print(f"finance missing section status: {missing.get('status_code')}")
    print(f"same refusal shape: {hidden.get('status_code') == missing.get('status_code') == 404}")


if __name__ == "__main__":
    anyio.run(main)
