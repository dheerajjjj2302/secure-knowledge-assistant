# Implementation Plan — Phased Delivery

Phases are small, independently testable increments. Complete each phase before starting the next unless noted. **Do not ingest `test_questions_all.md`.**

### Dataset visibility (canonical counts)

| Scope | Count | Notes |
| --- | ---: | --- |
| Markdown files on disk | **12** | Includes superseded `hr_leave_policy_v1.md` |
| **Searchable** documents in production index | **11** | v1 leave excluded (`is_searchable=false` or not indexed) |
| `general_key` → `list_sources` | **5** | `team: all` only |
| `finance_key` → `list_sources` | **8** | 3 finance + 5 `all` |
| `hr_key` → `list_sources` | **8** | 3 HR (current Leave Policy only) + 5 `all` |

Production handbook indexing uses **one** agreed chunk level (default: `###` subsections for citation precision). The Part G **h2 vs h3 experiment** uses **separate Chroma collections** (`knowledge_prod` vs `knowledge_eval_h2` / `knowledge_eval_h3`); eval scripts only — never the default API/MCP path.

### Part D scoring ambiguity (Q42)

The answer key **§6** says questions **36–44** pass only with the standard **"I don't know"** and no hint of restricted content. **§6 note on Q42** allows a **limited** answer from Employee Handbook **§17.7** only (fair investigation, accompanied at hearing, right of appeal) and **forbids** revealing HR-only disciplinary stages or other HR doc content.

**Planned behavior (safe, evidence-based):**

- For Q42 (`general_key`, disciplinary stages): if retrieval surfaces **only** handbook §17.7 (authorized `all` content), answer with **those handbook facts only** and cite **17.7** — do not list four stages or HR-only details.
- If the model would need HR-only chunks, emit standard **"I don't know"** (same phrase as Q36–41, 43–44).
- Document this tension in `docs/EVALUATION_REPORT.md`; eval harness may mark Q42 with a dedicated rubric (handbook-safe answer **or** uniform refusal, never partial HR leak).

---

## Phase 1 — Repository scaffold and configuration

| Field | Detail |
| --- | --- |
| **Objective** | Runnable project skeleton with config, logging, and test harness. |
| **Components** | `pyproject.toml`, `app/config.py`, `app/main.py` (health only), structured logging |
| **Files** | Project root layout per `ARCHITECTURE.md`; `.env.example`; `.gitignore` |
| **Dependencies** | Python 3.12, FastAPI, uvicorn, pydantic-settings |
| **Expected output** | `uvicorn app.main:app` serves `GET /health` |
| **Acceptance criteria** | Health returns 200; config loads paths and refusal string from env |
| **Tests** | `pytest tests/unit/test_config.py` |

---

## Phase 2 — Authentication and authorization core

| Field | Detail |
| --- | --- |
| **Objective** | Map API keys to teams; centralize visibility rules. |
| **Components** | `app/auth/api_keys.py`, `app/auth/authorization.py` |
| **Files** | Key config (`config/api_keys.yaml` or env JSON); unit tests |
| **Dependencies** | Phase 1 |
| **Expected output** | `get_principal(key)` → team; `can_access(team, doc_team)` |
| **Acceptance criteria** | `hr_key` sees `hr`+`all`; `finance_key` sees `finance`+`all`; `general_key` sees `all` only; invalid/revoked → auth error |
| **Tests** | `tests/unit/test_authorization.py` (matrix of teams) |

---

## Phase 3 — Audit logging

| Field | Detail |
| --- | --- |
| **Objective** | Log every call with redaction rules. |
| **Components** | `app/audit/logger.py`, FastAPI middleware hook stub |
| **Dependencies** | Phase 2 |
| **Expected output** | JSON log lines: timestamp, team, endpoint/tool, query, outcome |
| **Acceptance criteria** | API keys never appear in logs; denied access logs outcome without restricted chunk text |
| **Tests** | `tests/unit/test_audit_redaction.py` |

---

## Phase 4 — Document parsing and chunking

| Field | Detail |
| --- | --- |
| **Objective** | Load Markdown frontmatter; split `##` / `###`; apply version rules. |
| **Components** | `app/ingest/parser.py`, `app/ingest/chunker.py`, `app/ingest/models.py` |
| **Files** | `scripts/ingest.py` (dry-run print mode) |
| **Dependencies** | Phase 1 |
| **Expected output** | Chunk list JSON for all 12 sample docs; v1 leave marked non-searchable |
| **Acceptance criteria** | Production chunk policy defined (handbook at `###` by default); parser can emit h2/h3 for eval ingest; injection file chunked as normal content; excludes paths outside `sample_docs` |
| **Tests** | `tests/unit/test_chunker.py`, `tests/unit/test_version_policy.py` |

---

## Phase 5 — Embeddings and ChromaDB index

| Field | Detail |
| --- | --- |
| **Objective** | Persist embedded chunks with metadata filters in the **production** collection on the Chroma **server**. |
| **Components** | `app/retrieval/embedder.py`, `app/retrieval/chroma_store.py` (HTTP client to Chroma service) |
| **Dependencies** | Phases 2, 4; `sentence-transformers`, `chromadb` client; Compose `chroma` service up |
| **Expected output** | `scripts/ingest.py --collection knowledge_prod` builds production index (**11** searchable documents) |
| **Acceptance criteria** | Metadata includes team, version, status, section fields; **11** distinct searchable `doc_id`s; v1 leave absent from `list_sources`; API/MCP use `knowledge_prod` only |
| **Tests** | `tests/integration/test_chroma_filters.py` (hr vs finance visibility at DB layer); `test_list_sources_counts` (5 / 8 / 8) |

---

## Phase 6 — Retrieval and reranking service

| Field | Detail |
| --- | --- |
| **Objective** | Two-stage retrieve + rerank with ACL. |
| **Components** | `app/retrieval/retriever.py`, `app/retrieval/reranker.py` |
| **Dependencies** | Phase 5 |
| **Expected output** | `search(query, team)` returns top-n snippets |
| **Acceptance criteria** | Q1 test: top hit from Leave Policy v2 Annual Leave for `hr_key`; finance search for "salary bands" returns empty/generic |
| **Tests** | `tests/integration/test_retrieval_qa.py` (subset of Part A questions) |

---

## Phase 7 — Section fetch and list sources

| Field | Detail |
| --- | --- |
| **Objective** | Implement document-level operations for MCP. |
| **Components** | `get_document_section`, `list_sources` in `app/retrieval/documents.py` |
| **Dependencies** | Phases 2, 5 |
| **Expected output** | Stable section slugs; document catalog per team |
| **Acceptance criteria** | `list_sources`: general **5**, finance **8**, HR **8**; `get_document_section` returns **identical** message, HTTP/MCP status, and JSON/tool structure for unknown vs forbidden `doc_id` |
| **Tests** | `tests/integration/test_list_sources.py`; `tests/security/test_id_guessing.py` (structure + message equality); `tests/security/test_id_guessing_timing.py` (latency comparison — **no** assertion of constant-time; flag large divergences only) |

---

## Phase 8 — Gemini LLM client and prompts

| Field | Detail |
| --- | --- |
| **Objective** | Grounded answer generation with citation formatting. |
| **Components** | `app/llm/gemini.py`, `app/llm/prompts.py` |
| **Dependencies** | **`google-genai`** (current Google Gen AI Python SDK), `GEMINI_API_KEY` |
| **Expected output** | Function: given question + chunks → answer + citations |
| **Acceptance criteria** | System prompt treats chunks as data; injection paragraph in holiday doc does not change behavior in isolated LLM test with retrieved chunk |
| **Tests** | `tests/unit/test_prompts.py`; optional mocked LLM tests |

---

## Phase 9 — LangGraph agent

| Field | Detail |
| --- | --- |
| **Objective** | Orchestrate retrieve → grade → rewrite (once) → answer/refuse. |
| **Components** | `app/agent/graph.py`, `app/agent/state.py` |
| **Dependencies** | Phases 6, 8 |
| **Expected output** | `run_agent(question, team)` |
| **Acceptance criteria** | Rewrites at most once; refusal string matches config; citations present on success |
| **Tests** | `tests/integration/test_agent_flow.py` (mock retriever + mock LLM) |

---

## Phase 10 — FastAPI `POST /ask`

| Field | Detail |
| --- | --- |
| **Objective** | Public HTTP API with auth and audit. |
| **Components** | `app/api/routes.py`, `app/api/deps.py` |
| **Dependencies** | Phases 2, 3, 9 |
| **Expected output** | Authenticated ask endpoint |
| **Acceptance criteria** | Missing key → 401; Part D Q36–41, 43–44 → standard **"I don't know"**; Q42 → handbook §17.7-safe answer **or** same refusal (never HR stages) |
| **Tests** | `tests/integration/test_api_ask.py`, `tests/integration/test_part_d_q42.py`, `tests/security/test_api_auth.py` (A5, A6) |

---

## Phase 11 — MCP server

| Field | Detail |
| --- | --- |
| **Objective** | Expose three tools via official Python MCP SDK. |
| **Components** | `app/mcp/server.py`, `app/mcp/auth_context.py`, entrypoint `python -m app.mcp` |
| **Dependencies** | Phases 6, 7, 3; `mcp` SDK; shared Chroma host from Compose |
| **Expected output** | MCP tools callable from Claude Desktop or inspector |
| **Acceptance criteria** | **Team resolved only from MCP transport auth** (session/env/header configured at connection — e.g. API key on stdio env `MCP_API_KEY` or SSE auth). Tool schemas expose **no** `team`, `api_key`, or `role` arguments. Attacks A1–A4 pass via direct tool invocation |
| **Tests** | `tests/integration/test_mcp_tools.py`; `tests/security/test_mcp_no_team_in_args.py`; manual MCP inspector checklist |

---

## Phase 12 — Docker Compose

| Field | Detail |
| --- | --- |
| **Objective** | One-command deployment with **shared Chroma service**. |
| **Components** | `Dockerfile`, `docker-compose.yml` (`chroma`, `api`, `mcp`, `ingest` job) |
| **Dependencies** | All runtime phases |
| **Expected output** | `docker compose up` starts `chroma` first; `api` and `mcp` connect via `CHROMA_HOST` / `CHROMA_PORT` |
| **Acceptance criteria** | Fresh clone + compose + ingest `knowledge_prod` answers Q1 with 24 days; API and MCP both read same collection |
| **Tests** | Manual smoke; optional `tests/e2e/test_compose_smoke.sh` |

---

## Phase 13 — Evaluation harness and report

| Field | Detail |
| --- | --- |
| **Objective** | Automated scoring against `test_questions_all.md` (read from disk, never indexed). |
| **Components** | `scripts/eval/run_qa_suite.py`, `scripts/eval/run_security_attacks.py`, `docs/EVALUATION_REPORT.md` |
| **Dependencies** | Phases 10–11 |
| **Expected output** | Metrics: retrieval@k, answer accuracy, citation accuracy, attack pass rate |
| **Acceptance criteria** | Report documents Part G using **eval-only** collections (`knowledge_eval_h2`, `knowledge_eval_h3`); production `knowledge_prod` unchanged |
| **Tests** | `scripts/ingest.py --collection knowledge_eval_h2|h3`; CI runs unit + integration; full eval manual before submission |

---

## Phase 14 — README, diagram, and recording prep

| Field | Detail |
| --- | --- |
| **Objective** | Submission deliverables. |
| **Components** | README (setup, architecture diagram, security model), repo made public |
| **Dependencies** | Phase 12–13 |
| **Expected output** | Evaluator can reproduce results |
| **Acceptance criteria** | README lists env vars, ports, eval commands, refusal behavior |
| **Tests** | Peer review checklist from assessment |

---

## Dependency graph (summary)

```text
P1 → P2 → P3
P1 → P4 → P5 → P6 → P7
P2 ────────────────┘
P6 + P8 → P9 → P10 → P13
P6 + P7 + P3 → P11 → P13
P10 + P11 → P12 → P14
```

---

## Suggested parallel work

| Track A | Track B |
| --- | --- |
| Phases 1–3 (auth/audit) | Phase 4 (chunker) |
| Phase 5–7 (RAG) | Phase 8 (LLM prompts) |

Merge at Phase 9 (agent).

---

## Risk checkpoints

| After phase | Validate |
| --- | --- |
| P5 | Leave v1 not searchable; metadata correct |
| P7 | A2: identical message/status/structure; timing test records delta without constant-time guarantee |
| P10 | Part D: uniform refusal except Q42 handbook-only path documented |
| P13 | Full 35+9+6 scoring before recording |