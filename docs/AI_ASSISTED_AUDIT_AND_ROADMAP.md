# SupportIQ — AI-Assisted Development Audit, Tech Comparison & Roadmap

---

## 1. Retrospective Engineering Audit

### What We Built & Why
SupportIQ is a modular monolith customer support platform for fictional **ShopEase**, designed so an LLM **never** fabricates order/refund facts or independently authorizes refunds. Deterministic PostgreSQL + Python business logic handles all transactional truth, while Gemini/OpenRouter + `pgvector` RAG handle language understanding and policy retrieval.

### Key Modules, Files & Critical Logic
- **Auth & RBAC:** `backend/app/core/security.py` (Argon2id via bounded thread pool + PyJWT), `backend/app/dependencies/authorization.py` (live DB role & ownership checks).
- **Deterministic Business Rules:** `backend/app/services/policy.py` (`return_check()` enforcing 7d/14d/non-returnable/damaged-review rules; `add_business_days()` excluding weekends).
- **LLM Gateway:** `backend/app/llm/gateway.py` (`classify()` with strict wall-clock `deadline`), `sanitizer.py` (`sanitize_for_llm()`), `providers/gemini.py`, `providers/openrouter.py` (`max_tokens=256`, `reasoning.effort="none"`).
- **RAG Pipeline:** `backend/app/rag/chunker.py` (`chunk_text()`), `embeddings.py` (`GeminiEmbeddingProvider` + `DeterministicHashEmbeddingProvider`), `service.py` (`ingest_document()`, `retrieve_chunks()`, `rerank_candidates()`).
- **Agent, Memory & Escalation:** `backend/app/agent/workflow.py` (`run_support_agent()`, `validate_agent_reply()`), `entities.py` (`extract_entities()`), `api/v1/conversations.py`, `services/escalation_service.py` (`create_or_get_escalation_ticket()`).
- **Frontend:** `frontend/src/pages/CustomerDashboard.tsx`, `AgentDashboard.tsx`, `AdminDashboard.tsx`, `context/AuthContext.tsx`.

### Mistakes Made & Corrected During Development
1. **Unbounded OpenRouter Reasoning (`146,428 ms`):** Fixed by setting `max_tokens=256` and `reasoning={"effort": "none"}`, cutting max latency to `2,587 ms` (`-98.2%`).
2. **False `LIVE_VERIFIED` Exit Code `0`:** Fixed `verify_llm_gateway.py` to enforce per-case validation and strict exit codes (`0`/`1`/`2`).
3. **Ruff `src` Inconsistency:** Fixed `backend/pyproject.toml` (`src = ["backend", "."]` + `known-first-party`) so `ruff check` behaves identically from any directory.
4. **Accidental API Keys in `.env.example`:** Detected via `git diff`, kept out of Git history, transferred to `.env`, and restored `.env.example` placeholders.

### Remaining Technical Debt & Honest Weaknesses
- In-memory `SlidingWindowRateLimiter` and `MetricsRegistry` are single-process only (not shared across multiple Uvicorn workers).
- `backend/app/agent/workflow.py` uses a clean Python state machine rather than `langgraph` (which was avoided to prevent unnecessary dependency bloat, though LangGraph can replace `run_support_agent` later if multi-branch human interrupts grow).
- Full live PostgreSQL + Docker Compose end-to-end acceptance test could not execute in the final session because Docker Desktop's WSL2 daemon (`docker-desktop`) was stopped on the host.

---

## 2. Technology Comparison

| Layer | SupportIQ Choice | Alternatives | Recommendation |
|---|---|---|---|
| **API Framework** | FastAPI `0.168.5` | Django, Flask, Express | Keep FastAPI (async, Pydantic v2, OpenAPI). |
| **Database & Vectors** | PostgreSQL 16 + `pgvector` | Pinecone, Qdrant, FAISS | Keep `pgvector` (ACID joins with `users`/`orders` + HNSW + GIN FTS in one DB). |
| **LLM Providers** | Gemini `gemini-3.1-flash-lite` + OpenRouter `:free` | Ollama, OpenAI paid | Keep Gemini + OpenRouter for $0 portfolio; add paid tier only for production SLA. |
| **Agent Orchestration** | Bounded Python state machine | LangGraph, CrewAI | Keep simple state machine for 5-step flow; adopt LangGraph if complex cyclic graphs are needed. |
| **Frontend** | React 19 + TypeScript + Vite + Tailwind v4 | Next.js | Keep React+Vite SPA (no SSR needed behind authenticated dashboard). |

---

## 3. Prioritized Future Roadmap

| Priority | Item | Problem Solved | Effort |
|---|---|---|---|
| **P0** | Start Docker Desktop & run `compose.full.yaml` + full `pytest` (`98+` tests) | Verifies full-stack live E2E & DB migrations after host restart | Low |
| **P1** | Redis-backed rate limiter & multi-worker Prometheus (`prometheus_multiproc_dir`) | Enables horizontal backend scaling beyond 1 Uvicorn worker | Medium |
| **P1** | Playwright E2E browser suite in CI | Automated UI regression across Login -> Chat -> Escalate -> Agent Resolve | Medium |
| **P2** | Public holiday calendar in `add_business_days()` | Accurate regional bank-holiday refund ETAs | Low |
| **P3** | Semantic response caching & WhatsApp/Email channel adapters | Reduces free-tier LLM quota usage and expands support channels | High |
