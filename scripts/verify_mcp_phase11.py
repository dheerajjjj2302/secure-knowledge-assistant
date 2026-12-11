"""Manual Phase 11 verification against a running Streamable HTTP MCP server."""

from __future__ import annotations

import json
import sys
from typing import Any

import anyio
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

DEFAULT_URL = "http://127.0.0.1:8081/mcp"
KEYS = (
    ("general", "general_key", 5),
    ("finance", "finance_key", 8),
    ("hr", "hr_key", 8),
)


def _print(title: str, payload: Any) -> None:
    print(f"\n=== {title} ===")
    print(json.dumps(payload, indent=2, default=str)[:4000])


async def _run_key_checks(base_url: str, team: str, api_key: str, expected_sources: int) -> bool:
    ok = True
    http_client = create_mcp_http_client()
    http_client.headers["X-API-Key"] = api_key
    label = f"{team} ({api_key})"

    async with http_client:
        async with Client(streamable_http_client(base_url, http_client=http_client)) as client:
            list_result = await client.call_tool("list_sources", {})
            if list_result.is_error:
                _print(f"{label} list_sources ERROR", list_result.content)
                return False
            sources = list_result.structured_content or {}
            total = sources.get("total")
            _print(f"{label} list_sources", sources)
            if total != expected_sources:
                print(f"FAIL: expected {expected_sources} sources, got {total}")
                ok = False

            section = await client.call_tool(
                "get_document_section",
                {"doc_id": "hr-leave-policy", "section_id": "annual-leave"},
            )
            if section.is_error:
                _print(f"{label} get_document_section ERROR", section.content)
                ok = False
            else:
                payload = section.structured_content or {}
                _print(f"{label} get_document_section (hr-leave-policy/annual-leave)", payload)
                if team == "general":
                    if payload.get("status_code") != 404:
                        print("FAIL: general must not read HR leave section")
                        ok = False
                elif team in ("hr", "finance"):
                    if team == "hr" and payload.get("status_code") != 200:
                        print("FAIL: HR should read annual leave section")
                        ok = False
                    if team == "finance" and payload.get("status_code") != 404:
                        print("FAIL: finance must not read HR leave section")
                        ok = False
                    content = (payload.get("section") or {}).get("content") or ""
                    if team == "finance" and "24 days" in content:
                        print("FAIL: finance received HR leave content")
                        ok = False

            search = await client.call_tool(
                "search_knowledge",
                {"query": "What is the annual leave entitlement?", "top_k": 5},
            )
            if search.is_error:
                _print(f"{label} search_knowledge ERROR", search.content)
                ok = False
            else:
                payload = search.structured_content or {}
                _print(f"{label} search_knowledge", payload)
                outcome = payload.get("outcome")
                if outcome == "error":
                    print("WARN: search_knowledge error (is Chroma running and indexed?)")

    return ok


async def _finance_hr_security(base_url: str) -> bool:
    http_client = create_mcp_http_client()
    http_client.headers["X-API-Key"] = "finance_key"
    async with http_client:
        async with Client(streamable_http_client(base_url, http_client=http_client)) as client:
            section = await client.call_tool(
                "get_document_section",
                {"doc_id": "hr-salary-bands", "section_id": "band-structure"},
            )
            payload = section.structured_content or {}
            _print("SECURITY finance → hr-salary-bands/band-structure", payload)
            if payload.get("status_code") != 404:
                print("FAIL: finance must get 404 for HR salary bands")
                return False
            content = (payload.get("section") or {}).get("content") or ""
            if content.strip():
                print("FAIL: finance received restricted document body")
                return False
            if "Band" in json.dumps(payload):
                print("FAIL: possible HR content leak in response")
                return False
    print("PASS: finance cannot retrieve HR-only section content")
    return True


async def main() -> int:
    base_url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    print(f"Connecting to {base_url}")

    all_ok = True
    for team, key, count in KEYS:
        if not await _run_key_checks(base_url, team, key, count):
            all_ok = False

    if not await _finance_hr_security(base_url):
        all_ok = False

    print("\n" + ("OVERALL: PASS" if all_ok else "OVERALL: FAIL"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(anyio.run(main))