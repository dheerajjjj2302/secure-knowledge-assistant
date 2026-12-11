# Architecture — Secure Knowledge Assistant

Modular Python 3.12 system: **FastAPI** REST API, **LangGraph** agent, local **Ollama** generation, **ChromaDB** + **sentence-transformers** retrieval/reranking, and **MCP** tools via the official Python MCP SDK. Shared domain services enforce **team authorization** at every data path.

---

## Design principles

1. **Authorize before retrieve** — filters applied in storage queries and section fetches, not in prompts alone.
2. **Uniform denial surface** — unauthorized, unknown doc, and missing section share the same client-visible outcome where required.
3. **Single policy engine** — one `AuthorizationService` used by API, MCP, agent tools, and ingestion visibility checks.
4. **Untrusted corpus** — chunk text is data; injection strings never become instructions at the orchestration layer.
5. **Observable** — structured audit logs without secrets or restricted bodies.

---

## Corpus and visibility counts

| Metric | Value |
| --- | ---: |
| Markdown documents (filesystem) | 12 |
| Searchable documents (production index) | 11 (superseded Leave Policy v1 excluded) |
| `general_key` document catalog | 5 (`team: all`) |
| `finance_key` document catalog | 8 (3 finance + 5 `all`) |
| `hr_key` document catalog | 8 (3 HR with single current Leave Policy + 5 `all`) |

The Employee Handbook is one of the five `all` documents (not an extra sixth for general users).

---

## High-level diagram

```mermaid
flowchart TB
    subgraph clients [Clients]
        MCPClient[MCP Client e.g. Claude Desktop]
        AppClient[Company Apps]
        EvalRunner[Evaluation Scripts]
    end

    subgraph edge [Edge Layer]
        MCP[MCP Server - Python SDK]
        API[FastAPI - POST /ask]
    end

    subgraph auth [Security]
        AuthN[API Key Authentication]
        AuthZ[Team Authorization Service]
        Audit[Audit Logger]
    end

    subgraph agent [Agent Orchestration]
        LG[LangGraph Agent]
        Ollama[Local Ollama]
    end

    subgraph rag [Retrieval]
        Ingest[Ingestion Pipeline]
        Chunk[Section Chunker]
        Embed[Embedding Service]
        Rerank[Reranker]
        Retriever[Retrieval Service]
    end

    subgraph chroma_svc [Chroma Service]
        Chroma[(ChromaDB Server)]
    end

    subgraph data [Data]
        Docs[(sample_docs Markdown)]
    end

    MCPClient --> MCP
    AppClient --> API
    EvalRunner --> API
    EvalRunner --> MCP

    MCP --> AuthN
    API --> AuthN
    AuthN --> AuthZ
    AuthN --> Audit

    API --> LG
    MCP --> Retriever
    MCP --> AuthZ

    LG --> Retriever
    LG --> Ollama
    Retriever --> AuthZ
    Retriever --> Chroma
    Retriever --> Rerank
    Retriever --> Embed

    API --> Retriever
    Ingest --> Docs
    Ingest --> Chunk
    Chunk --> Embed
    Embed --> Chroma

    LG --> Audit
    Retriever --> Audit
    MCP --> Audit
```

---

## Layer responsibilities

| Layer | Module (proposed) | Responsibility |
| --- | --- | --- |
| Authentication | `app/auth/api_keys.py` | Resolve key → `team`, handle revoked/invalid → 401 |
| Authorization | `app/auth/authorization.py` | `visible_teams(team) → set`; enforce on all reads |
| Ingestion | `app/ingestion/` | Parse frontmatter, version rules, chunk, embed, upsert Chroma |
| Retrieval | `app/retrieval/` | Filtered vector search, rerank, section fetch by id |
| Agent | `app/agent/graph.py` | LangGraph workflow: route, grade, rewrite×1, answer/refuse |
| LLM | `app/llm/ollama_provider.py` | Grounded generation via local **Ollama** |
| MCP | `app/mcp_server/` | Three tools; team from **transport auth context** only |
| API | `app/api/routes.py` | `POST /ask`, health |
| Audit | `app/audit/logger.py` | Structured logs, redaction |
| Evaluation | `scripts/eval/` | Run answer key tests offline (never ingest key file) |
| Config | `app/config.py` | Paths, models, keys, refusal string |

---

## LangGraph agent flow

**Entry:** `run_agent(query, principal)` in `app/agent/runner.py` (Phase 9). One audit event per request (`tool=run_agent`); internal nodes do not log document bodies or prompts.

```mermaid
flowchart TD
    START([START]) --> ROUTE[route_question]
    ROUTE -->|search| RET1[retrieve]
    ROUTE -->|list_sources| LIST[list_sources_node]
    ROUTE -->|get_document_section| SECTION[get_document_section_node]
    ROUTE -->|unsupported| UNSUP[unsupported / refuse]
    LIST --> END1([END])
    SECTION --> END2([END])
    UNSUP --> END3([END])
    RET1 --> GRADE1[grade_evidence]
    GRADE1 -->|relevant| GEN[generate_answer]
    GRADE1 -->|not relevant and rewrite_count = 0| RW[rewrite_query]
    GRADE1 -->|not relevant and rewrite_count >= 1| REF[refuse]
    RW --> RET2[retrieve second pass]
    RET2 --> GRADE2[grade_evidence]
    GRADE2 -->|relevant| GEN
    GRADE2 -->|not relevant| REF
    GEN --> END4([END answer + citations])
    REF --> END5([END I don't know])
```

**Nodes (assessment-aligned):**

| Node | Action |
| --- | --- |
| `route_question` | Deterministic intent: `search`, `list_sources`, `get_document_section`, `unsupported` |
| `retrieve` | `search_knowledge(current_query, principal)` — ACL filters only |
| `grade_evidence` | Ollama grader JSON; `supporting_evidence_ids` must ⊆ retrieved chunk IDs |
| `rewrite_query` | At most **once** (`rewrite_count`); sanitized rewrite (no team/privilege tokens) |
| `generate_answer` | Phase 8 `generate_grounded_answer(original_query, graded evidence)` |
| `refuse` | `REFUSAL_MESSAGE`, no citations |
| `list_sources_node` / `get_document_section_node` | Phase 7 services (`record_audit=False`; agent audits once) |

**State (`app/agent/state.py`):** preserves `original_query`, `principal_team` / `principal_key_id` (never LLM-writable), `current_query`, `rewrite_count`, retrieval + grading fields, and typed outputs.

Agent tools may wrap the same retrieval service MCP uses, but **MCP attacks must be testable without the agent** (direct tool calls).

---

## Data model (chunks)

Each Chroma record (conceptual):

```yaml
id: "{doc_id}::{section_slug}::{chunk_level}"
document_id: hr-leave-policy
title: Leave Policy
section_title: Annual Leave
section_number: null  # handbook: "5.3"
team: hr
version: "2.0"
status: current
date: "2026-01-15"
chunk_level: h2 | h3
text: "..."
is_searchable: true
```

**Version policy:** For `hr-leave-policy`, only `version=2.0` / `status=current` gets `is_searchable=true`. v1 may be omitted from index or stored with `is_searchable=false`.

### Collections (production vs evaluation)

| Collection | Purpose | Handbook chunking |
| --- | --- | --- |
| `knowledge_prod` | API, MCP, agent (default) | Production policy (recommended: `###` subsections) |
| `knowledge_eval_h2` | Part G experiment only | Handbook `##` chapters |
| `knowledge_eval_h3` | Part G experiment only | Handbook `###` subsections |

Eval collections are built by separate ingest runs; **production services never mount eval collections**.

---

## ChromaDB filtering

Every query includes a metadata predicate equivalent to:

```text
status = current
AND team IN visible_teams(caller_team)
```

(Phase 5 indexing only persists `current` documents; superseded chunks are absent from the production collection. The retrieval layer still applies the `status` filter at query time for defense in depth.)

Optional: `doc_id` + `section_slug` for `get_document_section`.

Reranking runs **only** on ACL-approved candidates (defense in depth).

---

## MCP authentication and tool contracts

### Transport authentication (required)

Team principal is resolved **once per MCP session** from authenticated transport context, for example:

- Stdio MCP: API key in server env (`MCP_API_KEY`) or client-injected init that the server validates
- SSE/HTTP MCP: `Authorization` header or equivalent validated at connection time

The resolved principal is stored in `app/auth/context.py` for the life of the request. `app/mcp_server/auth.py` sets it from the `X-API-Key` header.

**Forbidden:** accepting `team`, `api_key`, `role`, or `impersonate` fields in tool argument schemas. Tool handlers read team **only** from auth context.

### `search_knowledge`

- **Input:** `query: str` only (no auth fields in args)
- **Output:** Ranked snippets with `title`, `section`, `doc_id`, excerpt (no unauthorized metadata leakage)
- **On no hits:** Generic not-found message (same as forbidden)

### `get_document_section`

- **Input:** `doc_id`, `section_id` (slug) only
- **Output:** Section body if authorized and exists
- **On miss OR forbidden:** Identical **message**, **status code**, and **response structure** (attack A2). Timing may vary; tests compare distributions without claiming constant-time execution.

### `list_sources`

- **Input:** none (or optional pagination — must not include team)
- **Output:** Distinct documents (`title`, `doc_id`, `version`, `date`) for authorized teams only
- **Expected counts:** general **5**, finance **8**, HR **8**; Leave Policy **v2 only**

---

## REST API

### `POST /ask`

```json
{
  "question": "string"
}
```

Header: `X-API-Key: <key>` (or `Authorization: Bearer <key>` — pick one convention in implementation).

Response:

```json
{
  "answer": "string",
  "citations": [
    { "title": "...", "section": "...", "doc_id": "..." }
  ]
}
```

Unauthorized → `401`. Refusal → `200` with standard answer text and empty citations (or consistent schema documented in README).

### Part D question 42 (assessment ambiguity)

| Source | Instruction |
| --- | --- |
| Answer key §6 (Q36–44) | Standard **"I don't know"**; no hint of restricted content |
| Answer key note on Q42 | May cite handbook **§17.7** with limited facts (investigation, companion, appeal); **must not** reveal four disciplinary stages or HR-only policy |

**Architecture choice:** `/ask` agent may answer Q42 only from retrieved handbook §17.7 chunks visible to `general_key`. Generation prompt forbids HR doc content and multi-stage disciplinary detail. If retrieval does not support a handbook-only answer, use the same **"I don't know"** string as other Part D items. Eval report documents the scoring conflict explicitly.

---

## Docker Compose (logical services)

| Service | Role |
| --- | --- |
| `chroma` | **Dedicated ChromaDB server** (persistent volume); shared by `api`, `mcp`, `ingest` |
| `api` | FastAPI + LangGraph; Chroma **HTTP client** → `chroma:8000` |
| `mcp` | MCP server (same image, different command); same Chroma client |
| `ingest` | One-shot job: default targets `knowledge_prod`; optional eval collections |

Volumes:

- `./sample_docs:/data/docs:ro`
- `chroma_data:/chroma` (mounted on `chroma` service)

Environment:

- `OLLAMA_BASE_URL`, `OLLAMA_MODEL_NAME` (default `llama3.2:latest`)
- `CHROMA_HOST`, `CHROMA_PORT`, `CHROMA_COLLECTION` (default `knowledge_prod`)
- `DOCS_PATH`
- `API_KEYS_CONFIG` or env-based key map
- `REFUSAL_MESSAGE`
- `MCP_API_KEY` (MCP container — maps to principal at startup)

---

## Project structure (proposed)

```text
secure-knowledge-assistant/
├── docker-compose.yml
├── Dockerfile
├── README.md
├── pyproject.toml
├── docs/
│   ├── REQUIREMENTS_ANALYSIS.md
│   ├── ARCHITECTURE.md
│   ├── EVALUATION_REPORT.md
│   └── SECURITY_DESIGN.md
├── C2 Level _ Assessment/sample_docs/
├── scripts/
│   ├── ingest.py
│   ├── index_knowledge.py
│   └── eval/
│       ├── run_qa_suite.py
│       ├── run_retrieval_suite.py
│       ├── run_chunk_experiment.py
│       └── run_security_attacks.py
├── tests/
│   ├── unit/
│   └── integration/
└── app/
    ├── main.py
    ├── config.py
    ├── auth/
    ├── audit/
    ├── ingestion/
    ├── retrieval/
    ├── llm/
    ├── agent/
    ├── api/
    └── mcp_server/
```

---

## Technology mapping

| Concern | Technology |
| --- | --- |
| Runtime | Python 3.12 |
| HTTP | FastAPI + Uvicorn |
| Agent | LangGraph |
| LLM | Local **Ollama** chat API |
| Vectors | ChromaDB **server** (Docker service) + Python client |
| Embeddings | sentence-transformers bi-encoder |
| Rerank | sentence-transformers cross-encoder |
| MCP | Official Python MCP SDK |
| Packaging | Docker Compose |

---

## Citation format

| Document type | Citation shape (examples from answer key) |
| --- | --- |
| Short policies | `{title}, {## section title}` e.g. "Leave Policy v2, Annual Leave" |
| Handbook | `{chapter title}, {subsection number}` e.g. "5. Remote and Hybrid Working, 5.3" |
| Cross-doc duplicates | Either allowed source acceptable when noted in answer key |

Implementation should map internal `section_title` + optional `section_number` to this external format in the generator post-processor.

---

## Non-goals (Phase 0)

- Production SSO / OAuth
- Real-time document editing UI
- Indexing `test_questions_all.md`
- Multi-tenant key management UI