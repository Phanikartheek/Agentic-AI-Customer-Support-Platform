# SupportIQ — 10-Module Implementation Roadmap

> **Project:** SupportIQ — Agentic AI Customer Support Platform
> **Document Role:** Historical Initial Implementation Roadmap (Superseded by [../PROGRESS.md](../PROGRESS.md) and [../CHANGELOG.md](../CHANGELOG.md) for the completed `v1.0.0` / `v1.1.0` releases)
> **Related Docs:** [PRD.md](./PRD.md) | [HLD.md](./HLD.md) | [LEARNING_GUIDE.md](./LEARNING_GUIDE.md) | [../PROGRESS.md](../PROGRESS.md)

---

## Module 1: Project Planning and Architecture *(Current — Complete)*
- **Learning Objectives:** Business problem framing, AI feasibility, system/DB/API design, security & evaluation planning.
- **Prerequisites:** Empty Git repo initialized on `main`.
- **Implementation Tasks:** Produce all 15 architecture & tracking documents in `docs/` and root.
- **Required Files:** `README.md`, `PROGRESS.md`, `.gitignore`, `.env.example`, `docs/*.md`.
- **Testing Requirements:** Cross-document consistency & contradiction review.
- **Acceptance Criteria:** All Module 1 docs complete, linked, and aligned with constraints.
- **Git Branch:** `main` (or `docs/module-1-architecture`)
- **Suggested Commit Message:** `docs: complete Module 1 planning and architecture documentation`
- **Expected Deliverables:** Complete planning blueprint.
- **Checklist:** `[x]` Planning docs `[x]` Architecture diagrams `[x]` Tracking files

---

## Module 2: Backend and Database Engineering
- **Learning Objectives:** FastAPI modular monolith, SQLAlchemy 2.x, Alembic migrations, PostgreSQL + `pgvector`, JWT RBAC, deterministic business rules.
- **Prerequisites:** Module 1 complete; Python 3.11 + Docker Desktop installed on Windows.
- **Implementation Tasks:** Scaffold `backend/app/`, Alembic setup, all 16 ORM models, synthetic seed script, auth/RBAC, order/refund/return-window/ticket services & endpoints.
- **Required Files:** `backend/requirements.txt`, `backend/alembic.ini`, `backend/app/main.py`, `models/`, `schemas/`, `services/`, `api/v1/`.
- **Testing Requirements:** `pytest` unit & integration tests for auth, IDOR isolation, and all category return-window edge cases.
- **Acceptance Criteria:** `AC-01`, `AC-02`, `AC-03`, `AC-07` pass.
- **Git Branch:** `feat/module-2-backend-db`
- **Suggested Commit Message:** `feat(backend): add FastAPI core, PostgreSQL models, auth, and deterministic services`
- **Expected Deliverables:** Working REST API for auth, orders, refunds, return checks, and tickets.
- **Checklist:** `[ ]` Alembic migration `[ ]` Synthetic seed `[ ]` Auth & RBAC `[ ]` Pytest suite

---

## Module 3: LLM Engineering
- **Learning Objectives:** Async LLM gateway, structured JSON outputs, prompt versioning, Gemini Free API + OpenRouter fallback.
- **Prerequisites:** Module 2 complete; Gemini & OpenRouter free API keys in `.env`.
- **Implementation Tasks:** Build `LLMGateway`, `PromptRegistry`, Pydantic structured output schemas, token/latency logging to `ai_execution_logs`, and `429` fallback logic.
- **Required Files:** `backend/app/ai/gateway.py`, `prompts/`, `schemas/ai.py`.
- **Testing Requirements:** `pytest` with mocked HTTP `429`/timeout verifying fallback and token logging.
- **Acceptance Criteria:** `AC-06` passes; `fallback_used` logged accurately.
- **Git Branch:** `feat/module-3-llm-gateway`
- **Suggested Commit Message:** `feat(ai): implement LLM gateway with Gemini primary, OpenRouter fallback, and prompt versioning`
- **Expected Deliverables:** Resilient LLM client + versioned prompt templates.
- **Checklist:** `[ ]` Gemini client `[ ]` OpenRouter fallback `[ ]` Prompt registry `[ ]` Fallback tests

---

## Module 4: RAG Engineering
- **Learning Objectives:** Document ingestion, chunking, `gemini-embedding-001`, `pgvector` similarity search, source citations.
- **Prerequisites:** Module 3 complete.
- **Implementation Tasks:** Build document upload endpoint (`POST /api/v1/kb/documents`), text chunker, Gemini embedder, vector search repository, and citation formatter.
- **Required Files:** `backend/app/ai/rag/chunker.py`, `embedder.py`, `retriever.py`, `api/v1/kb.py`.
- **Testing Requirements:** Integration test indexing synthetic policy docs and verifying vector retrieval + citations.
- **Acceptance Criteria:** Policy/product queries return relevant chunks with valid `document_id` citations.
- **Git Branch:** `feat/module-4-rag-core`
- **Suggested Commit Message:** `feat(rag): add document ingestion, Gemini embeddings, and pgvector retrieval`
- **Expected Deliverables:** End-to-end RAG ingestion and vector query pipeline.
- **Checklist:** `[ ]` Chunker `[ ]` Embedder `[ ]` KB API `[ ]` Vector search tests

---

## Module 5: Advanced Retrieval
- **Learning Objectives:** Hybrid search (`tsvector` + `pgvector` + RRF) and CPU cross-encoder reranking.
- **Prerequisites:** Module 4 complete.
- **Implementation Tasks:** Add PostgreSQL `search_tsv` GIN search, Reciprocal Rank Fusion, and `CrossEncoderReranker` (CPU-compatible), plus FAQ cache.
- **Required Files:** `backend/app/ai/rag/hybrid.py`, `reranker.py`, `cache.py`.
- **Testing Requirements:** Compare vector-only vs. hybrid+reranker on sample queries; measure CPU rerank latency.
- **Acceptance Criteria:** Hybrid + reranker runs cleanly on CPU within latency budget.
- **Git Branch:** `feat/module-5-advanced-retrieval`
- **Suggested Commit Message:** `feat(rag): add hybrid tsvector+pgvector search and CPU cross-encoder reranking`
- **Expected Deliverables:** Upgraded retrieval pipeline with FAQ caching.
- **Checklist:** `[ ]` Hybrid RRF `[ ]` CPU reranker `[ ]` FAQ cache `[ ]` Latency check

---

## Module 6: Agentic AI
- **Learning Objectives:** Controlled LangGraph `StateGraph`, read-only tool calling, conversation memory, human escalation.
- **Prerequisites:** Module 5 complete.
- **Implementation Tasks:** Implement LangGraph nodes (`PreCheck`, `ClassifyIntent`, `DeterministicTools`, `HybridRAG`, `SynthesizeReply`, `OutputValidator`, `Escalate`) and `POST /api/v1/chat/messages`.
- **Required Files:** `backend/app/ai/graph.py`, `tools.py`, `api/v1/chat.py`.
- **Testing Requirements:** Multi-turn conversation tests, complaint/damaged-item escalation tests, refund-block tests.
- **Acceptance Criteria:** `AC-04`, `AC-05`, `AC-07` pass.
- **Git Branch:** `feat/module-6-langgraph-agent`
- **Suggested Commit Message:** `feat(agent): build controlled LangGraph workflow with tool calling and human escalation`
- **Expected Deliverables:** Full conversational AI + human escalation backend.
- **Checklist:** `[ ]` LangGraph state machine `[ ]` Scoped tools `[ ]` Chat API `[ ]` Escalation tests

---

## Module 7: AI Evaluation and Guardrails
- **Learning Objectives:** Deterministic output validation, 100-case golden dataset, RAG & AI evaluation metrics, load testing.
- **Prerequisites:** Module 6 complete.
- **Implementation Tasks:** Harden `OutputValidator` (order ID, amount, date, refund status), create `eval/golden_dataset.json` (100 synthetic cases), build eval runner + load test script (10 simulated users).
- **Required Files:** `backend/app/ai/guardrails.py`, `backend/eval/golden_dataset.json`, `backend/eval/runner.py`.
- **Testing Requirements:** Run full 100-case eval + adversarial prompt-injection tests + 10-user load test.
- **Acceptance Criteria:** All metrics recorded honestly; guardrail tests pass 100%.
- **Git Branch:** `feat/module-7-eval-guardrails`
- **Suggested Commit Message:** `feat(eval): add deterministic output validator and 100-case AI/RAG evaluation suite`
- **Expected Deliverables:** Automated evaluation report & hardened guardrails.
- **Checklist:** `[ ]` Output validator `[ ]` 100-case dataset `[ ]` Eval runner `[ ]` 10-user load test

---

## Module 8: Frontend Integration
- **Learning Objectives:** React + TypeScript + Tailwind CSS UI for customers, human agents, and admins.
- **Prerequisites:** Module 7 complete.
- **Implementation Tasks:** Build login, customer chat + citations + feedback, order/refund views, agent ticket dashboard (view/reply/resolve), and admin KB upload UI + Playwright E2E tests.
- **Required Files:** `frontend/package.json`, `frontend/src/pages/*`, `frontend/tests/*.spec.ts`.
- **Testing Requirements:** Playwright E2E tests for customer login -> chat -> escalation -> agent reply & resolve.
- **Acceptance Criteria:** All core user journeys pass in Playwright.
- **Git Branch:** `feat/module-8-frontend`
- **Suggested Commit Message:** `feat(frontend): build React TypeScript Tailwind UI and Playwright E2E tests`
- **Expected Deliverables:** Complete web UI + E2E test suite.
- **Checklist:** `[ ]` Auth & Chat UI `[ ]` Agent Dashboard `[ ]` Admin KB UI `[ ]` Playwright E2E

---

## Module 9: Docker and CI/CD
- **Learning Objectives:** Multi-container Docker Compose, GitHub Actions CI pipeline, reproducible local builds.
- **Prerequisites:** Module 8 complete.
- **Implementation Tasks:** Write `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, and `.github/workflows/ci.yml`.
- **Required Files:** `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `.github/workflows/ci.yml`.
- **Testing Requirements:** `docker compose up --build` clean boot + GitHub Actions green run.
- **Acceptance Criteria:** Entire stack boots from a single command on Windows PowerShell.
- **Git Branch:** `feat/module-9-docker-cicd`
- **Suggested Commit Message:** `build(devops): add Docker Compose stack and GitHub Actions CI pipeline`
- **Expected Deliverables:** Containerized app + automated CI.
- **Checklist:** `[ ]` Dockerfiles `[ ]` docker-compose.yml `[ ]` GitHub Actions `[ ]` Clean boot test

---

## Module 10: Monitoring and Production Readiness
- **Learning Objectives:** Prometheus metrics, Grafana dashboards, retention cleanup jobs, final portfolio polish.
- **Prerequisites:** Module 9 complete.
- **Implementation Tasks:** Expose `/metrics` custom AI counters/histograms, provision Prometheus & Grafana configs, add 30d/90d retention cleanup script, finalize `README.md` & `PROGRESS.md`.
- **Required Files:** `monitoring/prometheus.yml`, `monitoring/grafana/dashboards/*`, `backend/app/core/metrics.py`.
- **Testing Requirements:** Verify `/metrics` scrape in Prometheus, Grafana dashboard panels, and retention cleanup unit tests.
- **Acceptance Criteria:** Full observability stack running; all 10 modules verified.
- **Git Branch:** `feat/module-10-monitoring`
- **Suggested Commit Message:** `feat(observability): add Prometheus metrics, Grafana dashboards, and retention jobs`
- **Expected Deliverables:** Complete, observable SupportIQ portfolio project.
- **Checklist:** `[ ]` Prometheus `/metrics` `[ ]` Grafana dashboards `[ ]` Retention job `[ ]` Final verification
