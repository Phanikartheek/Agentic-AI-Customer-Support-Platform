# SupportIQ — Zero-to-Hero Telugu-English Learning & Interview Guide

> **Teaching Rule:** Ee guide mana actual SupportIQ code ni textbook ga use chesi, simple Telugu-English lo fundamentals nunchi production engineering varaku nerpistundi.

---

## Part 1 — Curriculum Map (SupportIQ Files as Textbook)

1. **Business & Architecture (Topics 1–3):** `docs/BUSINESS_PROBLEM.md`, `docs/HLD.md` — Modular Monolith enduku choose chesam, 10,000 fictional daily requests vs 10 concurrent demo capacity difference enti.
2. **Python, Venv, OOP & Async (Topics 4–7):** `.venv`, `backend/requirements.txt`, `backend/app/llm/gateway.py` (`Protocol`, `@dataclass(frozen=True)`, `async/await`, `asyncio.timeout`).
3. **HTTP, FastAPI, Pydantic & DI (Topics 8–11):** `backend/app/main.py`, `backend/app/schemas/business.py`, `backend/app/core/config.py` (`BaseSettings`, `SecretStr`), `Depends(get_db)`.
4. **PostgreSQL, SQLAlchemy & Alembic (Topics 12–15):** `backend/app/models/*` (16 tables, UUID PKs, composite ownership FKs), `backend/alembic/versions/*`.
5. **Auth, JWT & RBAC (Topics 16–18):** `backend/app/core/security.py` (Argon2id thread-pool offload, PyJWT), `backend/app/dependencies/authorization.py` (live DB role checks, 401 vs 403 vs 404).
6. **LLM Gateway, Prompts & Structured Outputs (Topics 19–25):** `backend/app/llm/gateway.py` (`support-intent-v2`), `providers/gemini.py`, `providers/openrouter.py` (`max_tokens=256`, `reasoning.effort="none"`), `sanitizer.py`.
7. **Embeddings, pgvector, Chunking & RAG (Topics 26–31):** `backend/app/rag/chunker.py`, `embeddings.py` (`768`-dim), `service.py` (cosine + `tsvector` hybrid + reranking), `scripts/evaluate_rag.py` (`Hit Rate@3=1.0`, `MRR=0.9688`).
8. **Agents, Memory & Human-in-the-Loop (Topics 32–38):** `backend/app/agent/workflow.py`, `entities.py`, `tools.py`, `api/v1/conversations.py`, `services/escalation_service.py`.
9. **React, TypeScript, Testing, Docker & Observability (Topics 39–53):** `frontend/src/*`, `backend/tests/*`, `compose.full.yaml`, `.github/workflows/ci.yml`, `backend/app/core/metrics.py`.

---

## Part 2 — Git & GitHub Zero-to-Hero (From Actual SupportIQ History)

- `58eafd9`: `Merge pull request #3 from Phanikartheek/feat/module-2.3-auth-business-core` -> Auth, RBAC, Seeding, and 8 Business APIs merged to `main`.
- `7adac91` -> `0cbf060` -> `fee77b2` -> `7cb9546` (`feat/module-3-llm-gateway`): Gemini + OpenRouter live integration, strict verification exit codes, and `146,428 ms -> 2,587 ms` optimization.
- `e4494d1` (`feat/module-4-rag`): RAG ingestion, versioning, hybrid search, and evaluation.
- `369bd71` (`feat/module-5-7-agent-memory-escalation`): Support agent, multi-turn memory, and ticket escalation.
- `51ea883` (`feat/module-9-observability`): Prometheus `/metrics` and Admin analytics.
- `24c0227` (`feat/module-8-frontend`): React + TypeScript + Tailwind UI.
- `a7c2306` (`chore/docker-ci-load`): Dockerfiles, full-stack Compose, GitHub Actions CI, and 10-user load test.

---

## Part 3 — Interview & Career Preparation

### 30-Second Pitch
> "SupportIQ is a full-stack Agentic AI Customer Support Platform built with FastAPI, PostgreSQL/pgvector, Gemini Free API + OpenRouter fallback, and React/TypeScript. It answers policy questions using hybrid RAG with source citations, executes deterministic owner-scoped order/return/refund lookups, maintains multi-turn conversation memory, and automatically escalates damaged items, complaints, and refund approvals to human support agents."

### Key Technical Q&A
1. **Why not let the LLM query PostgreSQL or approve refunds directly?**
   - LLMs are probabilistic; financial calculations, return windows (`7d` vs `14d`), and authorization must be deterministic and enforced by backend code (`policy.py` + RBAC dependencies) so an AI hallucination or prompt injection can never leak another user's order or approve a refund.
2. **How did you fix OpenRouter's `146s` latency spike?**
   - `openrouter/free` routed to reasoning models emitting `4,131` thinking tokens. Adding `max_tokens=256` and `reasoning={"effort": "none"}` reduced max latency from `146,428 ms` to `2,587 ms` (`-98.2%`) and improved pass rate from `11/15` to `14/15`.
3. **Why `pgvector` inside PostgreSQL instead of Pinecone/Qdrant?**
   - Single-database ACID consistency: `documents`, `document_chunks` (GIN `tsvector`), and `embeddings` (`Vector(768)` HNSW) live alongside `users`, `orders`, and `tickets` with zero extra paid infrastructure.
