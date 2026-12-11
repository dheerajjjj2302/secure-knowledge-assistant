# Secure Knowledge Assistant

Team-scoped retrieval-augmented Q&A over internal policy documents, with MCP and REST interfaces, server-side authorization, and audit logging. This repository implements the C2 Level assessment.

Answers, grading, and query rewrite use a local Ollama model (`llama3.2:latest`). Docker Compose runs Chroma, ingest, the REST API, and MCP. Team access is enforced in server code from the API key, not from the question text.

```mermaid
flowchart TB
    subgraph clients [Clients]
        MCPClient[MCP client]
        AppClient[REST client]
    end
    subgraph edge [Edge]
        MCP[MCP server]
        API[FastAPI POST /ask]
    end
    subgraph security [Security]
        AuthN[API key authentication]
        AuthZ[Team authorization]
        Audit[Audit log]
    end
    subgraph agent [Agent]
        LG[LangGraph]
        Ollama[Local Ollama]
    end
    subgraph rag [Retrieval]
        Retriever[ACL search and rerank]
        Chroma[(ChromaDB knowledge_prod)]
    end
    MCPClient --> MCP
    AppClient --> API
    MCP --> AuthN
    API --> AuthN
    AuthN --> AuthZ
    AuthN --> Audit
    API --> LG
    LG --> Retriever
    LG --> Ollama
    MCP --> Retriever
    Retriever --> AuthZ
    Retriever --> Chroma
```

## Security model

| Rule | Behavior |
| --- | --- |
| Authentication | `X-API-Key`. Missing, unknown, and revoked keys return **401**. |
| Authorization | `hr` sees `hr`+`all`, `finance` sees `finance`+`all`, `general` sees `all` only. Filters run in retrieval, section fetch, and `list_sources`. |
| Uniform denial | A forbidden document and an unknown document return the same not-found result. |
| Refusal | Missing or unauthorized answers are exactly `REFUSAL_MESSAGE` (`I don't know`), with no citations. |
| Injection | Chunk text is untrusted data. Embedded instructions are not followed. |
| Audit | JSONL lines with timestamp, team, tool, sanitized query, and outcome. Raw keys and restricted document text are not logged. |
| Answer key | `test_questions_all.md` is excluded from ingestion. |

Details: `docs/SECURITY_DESIGN.md` and `docs/ARCHITECTURE.md`.

## Prerequisites

- [Python 3.12](https://www.python.org/downloads/)
- [uv](https://docs.astral.sh/uv/) for virtual environments and dependencies
- [Ollama](https://ollama.com/) with `llama3.2` pulled (`ollama pull llama3.2`). `llama3.2:latest` is the 3B model; `llama3.2:1b` is too small for reliable JSON answers.
- Docker, when using Compose (Phase 12). Ollama stays on the host; containers call `host.docker.internal:11434`.

## Project layout

```text
app/           # API, ingestion, retrieval, agent, MCP
docs/          # Architecture, security design, evaluation report
scripts/       # Ingest, index, evaluation
tests/         # Pytest suite
C2 Level _ Assessment/sample_docs/   # 12 Markdown knowledge files (not the answer key)
```

See `docs/ARCHITECTURE.md` for the full target architecture.

## Python environment setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and ensure it is on your `PATH`. On Windows, if `uv` is not recognized, use `python -m uv` instead of `uv` in the commands below.

From the repository root:

```bash
uv venv --python 3.12
```

Activate the virtual environment:

- Windows (PowerShell): `.venv\Scripts\Activate.ps1`
- macOS/Linux: `source .venv/bin/activate`

## Configuration

Copy the example environment file and adjust as needed:

```bash
copy .env.example .env
```

On macOS/Linux use `cp .env.example .env`.

**Required variable:** `REFUSAL_MESSAGE` (standard answer when the system cannot respond from authorized content).

The LLM is local Ollama (`OLLAMA_BASE_URL`, `OLLAMA_MODEL_NAME`). ChromaDB variables are documented in `.env.example`. Do not commit `.env`.

### API key authentication

Clients authenticate with the **`X-API-Key`** HTTP header. The server resolves the key to a **principal** (`team` + internal `key_id`). The team is **never** taken from the request body, query parameters, or tool arguments.

Configure keys using either:

1. **`API_KEYS_CONFIG`** — path to a YAML (or JSON) file (default: `config/api_keys.yaml`), or  
2. **`API_KEYS_JSON`** — inline JSON (overrides the file when set; useful for tests).

Copy `config/api_keys.yaml.example` to `config/api_keys.yaml` and replace placeholder values for local use. The committed `config/api_keys.yaml` contains **assessment evaluation key names** (`hr_key`, `finance_key`, `general_key`) for local development only.

Each key entry:

| Field | Description |
| --- | --- |
| `id` | Stable identifier for audit logs (not the secret) |
| `key` | API key secret presented by clients |
| `team` | `hr`, `finance`, or `general` |
| `status` | `active` or `revoked` |

Invalid, unknown, or revoked keys receive HTTP **401**. Raw keys are not logged or returned in error messages.

### Document visibility matrix

Access is enforced with `can_access(principal_team, doc_team)` in `app/auth/authorization.py` (single source of truth for later retrieval):

| Principal team | Can read documents tagged |
| --- | --- |
| HR | `hr`, `all` |
| Finance | `finance`, `all` |
| General | `all` only |

All other combinations are denied by default.

### Audit logging

Every API call (except health/OpenAPI static routes) generates one **audit event** via `record_audit_event()` in `app/audit/logger.py`. Handlers and future MCP/retrieval code call the same function.

| Field | Description |
| --- | --- |
| `timestamp` | UTC time in ISO 8601 form (`…Z`) |
| `team` | Principal team from the API key, or `unknown` when unauthenticated |
| `tool` | HTTP method + path (e.g. `GET /me`) or logical tool name (e.g. `search_knowledge`) |
| `query` | User-supplied query text when applicable; otherwise `null` |
| `outcome` | e.g. `success`, `auth_denied`, `denied`, `not_found`, `failed`, `error` |

Events are appended to **JSON Lines** storage (default: `logs/audit.jsonl`). Override with **`AUDIT_LOG_PATH`**.

Example:

```json
{"timestamp":"2026-12-08T10:30:00Z","team":"hr","tool":"search_knowledge","query":"What is the annual leave entitlement?","outcome":"success"}
```

**Privacy rules (never stored in audit events):** raw API keys, auth headers, retrieved document text, embeddings, or LLM prompts/context. User queries are sanitized (control characters removed; obvious credential patterns redacted).

Integration test helper: `POST /audit/demo` with `X-API-Key` and body `{"query":"..."}` records an explicit `audit_demo` tool event.

### Knowledge-base ingestion (Phase 4)

**Directory:** `DOCS_PATH` (default `C2 Level _ Assessment/sample_docs`) — flat `*.md` files only.

**Never ingested:** `test_questions_all.md` (evaluation answer key), files outside `DOCS_PATH`, and documents whose frontmatter `status` is not exactly `current` (e.g. superseded Leave Policy v1).

**Frontmatter (required):** `title`, `doc_id`, `team` (`hr` | `finance` | `all`), `date` (ISO), `version`, `status`. Optional fields (e.g. `confidentiality`) are preserved.

**Sections:** `##` headings define primary sections; nested `###` subsections remain in section content and chunk metadata (`subsection_title`, `subsection_number`).

**Chunking (production):** primary boundary = `##` section; large sections split on paragraph/table/code boundaries with configurable overlap. Token sizes use an estimated count: `ceil(word_count × INGEST_TOKENS_PER_WORD)` (default **1.33** words per token). Defaults: **450** target / **50** overlap tokens.

**Authorization:** ingestion only stores `team` metadata; access control remains `can_access()` in Phase 2 (retrieval enforces later).

Run ingestion and print summary:

```bash
uv run python scripts/ingest.py --source "C2 Level _ Assessment/sample_docs"
```

Write full JSON (documents, chunks, skips, errors):

```bash
uv run python scripts/ingest.py --output build/ingestion.json
```

Ingestion tests:

```bash
uv run pytest tests/unit/test_ingestion.py -v
```

### Embeddings and ChromaDB indexing (Phase 5)

**Embedding model:** `sentence-transformers/all-MiniLM-L6-v2` (default via `EMBEDDING_MODEL_NAME`) runs **locally** with Sentence Transformers. Document text is not sent to an external embedding API. Vectors are **384-dimensional** and L2-normalized for cosine search.

**ChromaDB:** the application uses `chromadb.HttpClient` (`CHROMA_HOST`, `CHROMA_PORT`). Do not use a shared on-disk `PersistentClient` across containers.

Start a standalone Chroma server locally (example):

```bash
docker run --rm -p 8000:8000 chromadb/chroma
```

Index the knowledge base (ingest → embed → upsert):

```bash
uv run python scripts/index_knowledge.py --source "C2 Level _ Assessment/sample_docs"
```

Collection statistics:

```bash
uv run python scripts/index_knowledge.py --stats-only
```

**Collection name:** `CHROMA_COLLECTION` (default `knowledge_prod`; you may use e.g. `company_knowledge`).

**Stored metadata per vector:** `doc_id`, `title`, `team`, `date` (ISO string), `version`, `status`, `section_title`, `subsection_title`, `chunk_index`, `source_filename`. Chroma ID = Phase 4 `chunk_id`.

**Idempotent re-indexing:** chunk IDs are deterministic. Re-running indexing **upserts** existing IDs and deletes **stale chunk IDs per `doc_id` only** after successful upsert. Superseded Markdown and `test_questions_all.md` never enter the pipeline (Phase 4 rules). Authorization is **not** enforced in the vector repository; Phase 2 `can_access()` applies in retrieval (Phase 6+).

Phase 5 tests:

```bash
uv run pytest tests/unit/test_embeddings.py tests/unit/test_vectorstore.py tests/unit/test_indexing.py -v
```

### Secure retrieval and reranking (Phase 6)

**Entry point:** `search_knowledge(query, principal)` in `app/retrieval/service.py` (framework-agnostic; no FastAPI or MCP yet).

**Flow:**

1. Validate the Phase 2 `Principal` (team from API key only — never from caller-supplied team fields).
2. Build a server-side Chroma metadata filter: `status = current` and `team IN visible_document_teams(principal)` via `can_access()` / `visible_document_teams()` in `app/auth/authorization.py`.
3. Embed the query locally (Phase 5 `EmbeddingService`).
4. Vector search with **`RETRIEVAL_CANDIDATE_TOP_K`** (default **20**) through `VectorStoreRepository.similarity_search` — **always** with the authorized `where` clause (no unrestricted search).
5. Post-filter candidates with `can_access()` and `status == current` (defense in depth).
6. Optional local rerank with **`BAAI/bge-reranker-base`** (`RERANKER_MODEL_NAME`); disable with `RERANKER_ENABLED=false`.
7. Return up to **`RETRIEVAL_FINAL_TOP_K`** (default **5**) `EvidenceItem` rows with citation metadata.

**Scores:** `vector_distance` (Chroma cosine distance) and `rerank_score` (cross-encoder) are separate fields — not interchangeable.

**Audit:** each call records `tool=search_knowledge`, the user query, and outcome via `record_audit_event()` — never retrieved passage text.

**Configuration** (see `.env.example`): `RETRIEVAL_CANDIDATE_TOP_K`, `RETRIEVAL_FINAL_TOP_K`, `RERANKER_ENABLED`, `RERANKER_MODEL_NAME`, `RERANKER_BATCH_SIZE`, optional `RETRIEVAL_MIN_RERANK_SCORE`.

Example evidence shape (from unit tests):

```python
EvidenceItem(
    chunk_id="a::0000",
    doc_id="doc-a",
    title="Employee Handbook",
    source_filename="handbook.md",
    version="2.1",
    team="all",
    date="2026-03-01",
    section_title="17. Disciplinary",
    subsection_title="17.7 Fair process",
    chunk_index=0,
    content="appeal hearing companion",
    vector_distance=0.05,
    rerank_score=42.0,
)
```

Phase 6 tests:

```bash
uv run pytest tests/unit/test_retrieval.py tests/unit/test_retrieval_security.py -v
```

Optional live Chroma integration (requires indexed collection and `CHROMA_INTEGRATION=1`):

```bash
set CHROMA_INTEGRATION=1
uv run pytest tests/integration/test_retrieval_chroma.py -v
```

### Document sections and source listing (Phase 7)

**Module:** `app/documents/` (framework-agnostic; no MCP tools yet).

| Function | Purpose |
| --- | --- |
| `get_document_section(doc_id, section_id, principal)` | Return one `##` section (with `###` subsection metadata) from the Phase 4 catalog |
| `list_sources(principal)` | List **current** documents visible under `can_access()` |

**Catalog:** loaded from `DOCS_PATH` via the Phase 4 `ingest_documents()` pipeline (same searchable set as indexing — **11** documents; superseded Leave Policy v1 excluded). Section identifiers use `slugify()` from `app/ingestion/slugs.py` (same slugs as chunk IDs, e.g. `Band Structure` → `band-structure`).

**Authorization:** both functions accept only the Phase 2 `Principal`. Team is never taken from request arguments.

**Generic not-found (A2):** missing `doc_id`, forbidden `doc_id`, invalid identifiers, and missing `section_id` on an authorized document all return the same envelope:

- `status_code`: `404`
- `message`: `The requested resource was not found.`
- `document`: `null`
- `section`: `null`

There is no `403` or “forbidden” body for section fetch. Unauthorized attempts are audited with `outcome=denied` internally; the caller still sees the generic not-found payload.

**`list_sources` counts (sample corpus):**

| Principal | Documents |
| --- | ---: |
| `general` | **5** (`team: all` only) |
| `finance` | **8** (3 finance + 5 `all`) |
| `hr` | **8** (3 hr + 5 `all`; Leave Policy **v2.0** only) |

Example (Python):

```python
from app.auth.api_keys import get_principal
from app.documents import get_document_section, list_sources

principal = get_principal("hr_key")
section = get_document_section("hr-salary-bands", "band-structure", principal)
sources = list_sources(principal)
```

**Audit:** `tool=get_document_section` (query: `doc_id=…;section_id=…`) or `tool=list_sources` — outcomes `success`, `not_found`, or `denied`. No document bodies, titles from restricted docs, or API keys in audit events.

Phase 7 tests:

```bash
uv run pytest tests/unit/test_document_access.py tests/unit/test_source_listing.py -v
```

### Grounded LLM answers (Phase 8)

**Module:** `app/llm/`

| Piece | Role |
| --- | --- |
| `LLMAnswerProvider` | Provider-neutral interface (`app/llm/provider.py`) |
| `OllamaAnswerProvider` | Local Ollama chat (`app/llm/ollama_provider.py`), selected by `get_answer_provider()` |
| `generate_grounded_answer()` | Question + authorized evidence → validated `AnswerResponse` |
| `answer_question()` | Phase 6 `search_knowledge` → LLM → citations (`app/llm/answer_generator.py`) |
| `prompts.py` | System rules + delimited evidence blocks |
| `validation.py` | JSON parsing, chunk-ID checks, numeric/term guards, citation assembly |

**Configuration** (`.env`): `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`), `OLLAMA_MODEL_NAME` (default `llama3.2:latest`), `OLLAMA_TEMPERATURE`, `OLLAMA_MAX_OUTPUT_TOKENS`, `OLLAMA_TIMEOUT_SECONDS`. Uses existing `REFUSAL_MESSAGE` for abstention (`I don't know`). Start Ollama before `/ask`. Smoke check: `uv run python scripts/smoke_ollama.py`.

**Grounding:** The model receives only Phase 6 evidence. Team is **not** embedded in prompts. The model returns JSON (`abstain`, `answer`, `cited_chunk_ids`); citations are built from trusted `EvidenceItem` metadata, not from model-invented doc IDs.

**Citations:** Formatted like `[Leave Policy, Section Annual Leave] (v2.0)` appended when missing from the model text.

**Abstention:** No evidence, model `abstain`, unknown chunk IDs, conflicting versions, invented numbers/terms, or provider errors → exact `REFUSAL_MESSAGE`, empty citations.

**Prompt injection:** Evidence from `all_office_holiday_list.md` is wrapped in `----- BEGIN EVIDENCE -----` / `END` with explicit “untrusted reference data” instructions; system prompt forbids following embedded instructions.

Example:

```python
from app.auth.api_keys import get_principal
from app.llm import answer_question

response = answer_question("How many annual leave days?", get_principal("hr_key"))
```

Phase 8 tests (mocked LLM, no API key):

```bash
uv run pytest tests/unit/test_answer_generator.py -v
```

### LangGraph agent (Phase 9)

**Why LangGraph:** explicit nodes for routing, retrieval, grading, one-time rewrite, answer generation, and refusal — bounded graph (no infinite loops), testable with injected dependencies, and independent of FastAPI/MCP.

**Entry point:** `run_agent(query, principal)` → `AgentRunResult` (`app/agent/runner.py`).

| Stage | Behavior |
| --- | --- |
| Route | `search` (default), `list_sources`, `get_document_section`, or `unsupported` |
| Retrieve | Phase 6 `search_knowledge` with `current_query` and server-bound principal |
| Grade | Ollama JSON grader; only retrieved `chunk_id`s may be marked supporting |
| Rewrite | **Once** if first grade fails; `rewrite_count` capped at 1 |
| Answer | Phase 8 `generate_grounded_answer` using **original** question + graded evidence |
| Refuse | Exact `REFUSAL_MESSAGE`, `abstained=true`, no citations |

**Security:** Principal is stored as `principal_team` + `principal_key_id` in graph state; rewrites reject team/privilege phrases; evidence is untrusted in grader/answer prompts; authorization remains in retrieval/document services.

**Audit:** one `run_agent` event per invocation (includes `;rewritten=1` in query field when rewrite occurred). Document services skip duplicate audit when called from the agent.

See `docs/ARCHITECTURE.md` for the Mermaid workflow (second retrieval + refusal path).

```python
from app.agent import run_agent
from app.auth.api_keys import get_principal

result = run_agent("How many annual leave days?", get_principal("hr_key"))
```

Phase 9 tests:

```bash
uv run pytest tests/unit/test_agent_graph.py -v
```

### REST API `POST /ask` (Phase 10)

**Authentication:** `X-API-Key` header (Phase 2 dependency). Request body is only `{"query": "..."}` (max 2,000 chars, non-empty after trim).

**Handler:** `app/api/ask.py` calls `run_agent(..., record_audit=False)` and records a single audit event with `tool=ask` (HTTP middleware audit skipped for successful `/ask` to avoid duplicates).

**Example:**

```bash
curl -s -X POST http://127.0.0.1:8080/ask \
  -H "Content-Type: application/json" \
  -H "X-API-Key: hr_key" \
  -d "{\"query\":\"How many annual leave days are employees entitled to?\"}"
```

Response fields: `answer`, `citations` (`doc_id`, `document_title`, `section`, `version`), `abstained`.

Phase 10 tests:

```bash
uv run pytest tests/unit/test_ask_api.py -v
```

## Docker Compose

From the repository root, with Ollama already serving `llama3.2:latest` on the host:

```bash
docker compose up --build
```

| Service | Port | Role |
| --- | --- | --- |
| `chroma` | 8000 | Shared Chroma server (`knowledge_prod`) |
| `ingest` | — | One-shot index of `C2 Level _ Assessment/sample_docs`, then exits |
| `api` | 8080 | `POST /ask` |
| `mcp` | 8081 | Streamable HTTP MCP at `/mcp` |

The API and MCP containers call Ollama at `http://host.docker.internal:11434`. The first start downloads the embedding and reranker models into the `hf_cache` volume. `test_questions_all.md` is not mounted into the ingest job.

## Evaluation

```bash
uv run python scripts/eval/run_inprocess_answers.py
uv run python scripts/eval/run_qa_suite.py --base-url http://127.0.0.1:8080
uv run python scripts/eval/run_security_attacks.py --base-url http://127.0.0.1:8080 --mcp-url http://127.0.0.1:8081/mcp
```

Retrieval hit rate and the Part G chapter-versus-subsection comparison (separate collections `knowledge_eval_h2` and `knowledge_eval_h3`; production stays `knowledge_prod`):

```bash
uv run python scripts/eval/run_retrieval_suite.py
uv run python scripts/eval/run_chunk_experiment.py
```

See `docs/EVALUATION_REPORT.md` for measured scores and the handbook-only path for question 42. The answer key is read by the harness and is never indexed.

## Screen recording (4–5 minutes)

1. Show `docker compose up` or the local Chroma, API, and MCP processes, plus Ollama.
2. `hr_key`: annual leave is **24** days, cited to Leave Policy v2 (not 20).
3. `finance_key`: salary bands returns exactly `I don't know`.
4. `list_sources`: general 5, finance 8, HR 8.
5. Missing API key returns 401.
6. Point at `docs/EVALUATION_REPORT.md` for retrieval and answer metrics.

## Install dependencies

```bash
uv sync --all-extras
```

Production runtime only (no dev tools):

```bash
uv sync
```

## Run the FastAPI application

```bash
uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8080
```

- Health check: [http://127.0.0.1:8080/health](http://127.0.0.1:8080/health)
- Auth probe (requires header): `GET /me` with `X-API-Key: hr_key` → `{"team":"hr"}`
- OpenAPI UI (development): [http://127.0.0.1:8080/docs](http://127.0.0.1:8080/docs)

## Run tests

Full suite (Phase 1 + Phase 2):

```bash
uv run pytest
```

Authentication and authorization:

```bash
uv run pytest tests/unit/test_authorization.py -v
```

Audit logging:

```bash
uv run pytest tests/unit/test_audit.py -v
```

Ingestion:

```bash
uv run pytest tests/unit/test_ingestion.py -v
```

Embeddings / vector store / indexing:

```bash
uv run pytest tests/unit/test_embeddings.py tests/unit/test_vectorstore.py tests/unit/test_indexing.py -v
```

Retrieval and security:

```bash
uv run pytest tests/unit/test_retrieval.py tests/unit/test_retrieval_security.py -v
```

Document access and source listing:

```bash
uv run pytest tests/unit/test_document_access.py tests/unit/test_source_listing.py -v
```

Grounded answer generation:

```bash
uv run pytest tests/unit/test_answer_generator.py -v
```

LangGraph agent:

```bash
uv run pytest tests/unit/test_agent_graph.py -v
```

POST /ask API:

```bash
uv run pytest tests/unit/test_ask_api.py -v
```

Lint (optional):

```bash
uv run ruff check app tests
```

## License

Assessment submission — see course/assessment instructions.