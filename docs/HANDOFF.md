# Handoff — Secure Knowledge Assistant (Phases 1–11 complete)

Use this note to resume work on another machine. **Phases 12+ (Docker Compose, evaluation harness, README polish) are not started.**

## Repository

- **GitHub:** https://github.com/dheerajjjj2302/secure-knowledge-assistant.git
- **Branch:** `main` (initial push through Phase 11)

## What is implemented (Phases 1–11)

| Phase | Capability |
| --- | --- |
| 1–3 | Config, API-key auth (`X-API-Key`), audit JSONL |
| 4–5 | Ingestion, chunking, embeddings, Chroma indexing |
| 6–7 | ACL retrieval + rerank, document section + `list_sources` |
| 8 | Gemini grounded answers |
| 9 | LangGraph agent |
| 10 | `POST /ask` REST API |
| 11 | MCP server (Streamable HTTP): `search_knowledge`, `get_document_section`, `list_sources` |

**Not implemented:** MCP was planned under `docs/ARCHITECTURE.md` as `app/mcp/`; code lives in **`app/mcp_server/`**. Phase 12 Docker, Phase 13 eval, Phase 14 submission docs.

## Quick start (new machine)

### Prerequisites

- Python **3.12+**
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- Git
- Optional: Docker (for Chroma later in Phase 12; local dev can use `chroma run`)

### 1. Clone and install

```bash
git clone https://github.com/dheerajjjj2302/secure-knowledge-assistant.git
cd secure-knowledge-assistant
uv sync --all-extras
```

### 2. Environment

```bash
cp .env.example .env
```

Edit `.env`:

- **`REFUSAL_MESSAGE`** — required (e.g. `I don't know`)
- **`GEMINI_API_KEY`** — required for `/ask` and live Gemini tests
- **`GEMINI_MODEL_NAME`** — account-dependent (e.g. `gemini-3.5-flash-lite` if `gemini-2.5-flash` 404s)
- **`API_KEYS_CONFIG`** — default `config/api_keys.yaml` (`general_key`, `finance_key`, `hr_key`)
- **`DOCS_PATH`** — `C2 Level _ Assessment/sample_docs` (relative to repo root)

Never commit `.env`. Rotate any key that was pasted in chat.

### 3. Chroma + index (needed for `search_knowledge` / agent RAG)

**Terminal A — Chroma HTTP server:**

```bash
uv run chroma run --path .chroma-data --port 8000
```

**Terminal B — one-time index:**

```bash
uv run python scripts/index_knowledge.py
```

Expect `knowledge_prod`, ~97 chunks from 11 documents.

### 4. Run services

**REST API** (default port 8080 — adjust if busy):

```bash
uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8080
```

**MCP server** (default `MCP_PORT=8081`; on some Windows hosts 8081 is blocked — use `18765`):

```bash
# PowerShell
$env:MCP_PORT=18765
uv run python -m app.mcp_server.server
```

URL: `http://127.0.0.1:<MCP_PORT>/mcp` with header `X-API-Key: <key>`.

### 5. Verify

```bash
uv run pytest -q
uv run python scripts/verify_mcp_phase11.py http://127.0.0.1:18765/mcp
```

Live MCP checklist (manual): `list_sources` counts — general **5**, finance **8**, HR **8**; finance cannot `get_document_section` on `hr-salary-bands`.

**Eval questions** (`C2 Level _ Assessment/test_questions_all.md`) must **never** be indexed.

## API keys (dev)

| Key | Team |
| --- | --- |
| `general_key` | general |
| `finance_key` | finance |
| `hr_key` | hr |

## MCP client snippet

```json
{
  "mcpServers": {
    "secure-knowledge-assistant": {
      "url": "http://127.0.0.1:8081/mcp",
      "headers": { "X-API-Key": "hr_key" }
    }
  }
}
```

## Suggested next steps (Phase 12+)

1. **Phase 12** — `docker-compose.yml` (chroma, api, mcp, ingest job)
2. **Phase 13** — `scripts/eval/`, `docs/EVALUATION_REPORT.md`
3. **Phase 14** — README diagram, recording prep, public repo checklist

## Local paths worth knowing

| Path | Purpose |
| --- | --- |
| `app/mcp_server/` | Phase 11 MCP |
| `app/agent/` | LangGraph |
| `app/api/ask.py` | `/ask` |
| `scripts/index_knowledge.py` | Index `knowledge_prod` |
| `scripts/verify_mcp_phase11.py` | Live MCP smoke |
| `docs/IMPLEMENTATION_PLAN.md` | Full phase plan |

## Test baseline

Last known: **170 passed, 1 skipped** (`pytest -q`), plus MCP integration test with Chroma running.