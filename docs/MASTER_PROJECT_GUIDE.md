# SupportIQ — Master Architecture, Deployment & Verification Guide

> **Repository:** `https://github.com/Phanikartheek/Agentic-AI-Customer-Support-Platform`  
> **Architecture:** Modular Monolith (Python 3.13.13 + FastAPI + Async SQLAlchemy + PostgreSQL 16/`pgvector` + React/TypeScript/Tailwind + Prometheus/Grafana)

---

## 1. End-to-End System Architecture

```mermaid
flowchart LR
  UI["React + TypeScript + Tailwind SPA (:5173)"] -->|"JWT Bearer /api/v1/*"| API["FastAPI Modular Monolith (:8000)"]
  API -->|"Auth / RBAC / Business"| DB[("PostgreSQL 16 + pgvector (:5433)")]
  API -->|"RAG Hybrid Search (cosine + tsvector)"| DB
  API -->|"Sanitized Intent Classification"| GEM["Gemini Free API (gemini-3.1-flash-lite, 4s)"]
  GEM -.->|"Timeout / 429 / 5xx Fallback"| OR["OpenRouter Free (openrouter/free, 6s, max_tokens=256)"]
  PROM["Prometheus (:9090)"] -->|"Scrape /metrics"| API
  GRAF["Grafana (:3000)"] --> PROM
```

---

## 2. Module Inventory & Verified Status Matrix

| Module | Scope | Status | Primary Files |
|---|---|---|---|
| **1. Discovery & Design** | Business problem, feasibility, PRD, HLD, LLD, DB, API | **Completed** | `docs/BUSINESS_PROBLEM.md`, `docs/AI_FEASIBILITY.md`, `docs/PRD.md`, `docs/HLD.md` |
| **2.1–2.3 Backend & Business** | FastAPI, PostgreSQL/pgvector, Alembic, JWT/Argon2id, RBAC, 8 business APIs | **Implemented & Previously DB-Verified** | `backend/app/api/v1/auth.py`, `business.py`, `backend/app/services/policy.py` |
| **3.1–3.3 LLM Gateway** | Gemini + OpenRouter free adapters, `support-intent-v2`, `4s/6s/10s` timeouts, sanitizer | **Implemented & Live-Verified** | `backend/app/llm/gateway.py`, `providers/gemini.py`, `openrouter.py`, `sanitizer.py`, `service.py` |
| **4. RAG & Knowledge Base** | Cleaning, chunking, SHA-256 dedup, versioning, `pgvector`+FTS hybrid search, reranking | **Implemented & Offline-Verified** *(DB runtime blocked while Docker stopped)* | `backend/app/rag/chunker.py`, `embeddings.py`, `service.py`, `corpus.py`, `api/v1/knowledge.py` |
| **5. Agent Orchestration** | Entity extraction, multi-turn resolution, owner-scoped tools, reply validation | **Implemented & Offline-Verified** | `backend/app/agent/entities.py`, `tools.py`, `workflow.py` |
| **6. Conversation Memory** | Owner-scoped sessions, idempotent turns, history context, 1–5 feedback | **Implemented & Offline-Verified** | `backend/app/api/v1/conversations.py`, `schemas/conversation.py` |
| **7. Human Escalation** | Duplicate-safe ticket creation, `[AI-Generated Summary]`, least-loaded agent assignment | **Implemented & Offline-Verified** | `backend/app/services/escalation_service.py` |
| **8. Frontend** | React + TS + Tailwind Customer, Agent, and Admin portals + protected routes | **Implemented, Tested & Built** | `frontend/src/pages/*`, `frontend/src/components/*`, `frontend/src/lib/api.ts` |
| **9. Observability** | `/metrics` Prometheus exposition, Admin analytics & AI logs, Grafana datasource | **Implemented & Offline-Verified** | `backend/app/core/metrics.py`, `api/v1/admin.py`, `monitoring/*` |
| **10–13. Docker, CI, Load** | Dockerfiles, `compose.full.yaml`, `.github/workflows/ci.yml`, 10-user load test | **Implemented; Docker Stack Blocked on Host** | `backend/Dockerfile`, `frontend/Dockerfile`, `compose.full.yaml`, `.github/workflows/ci.yml` |

---

## 3. Agent & Human Escalation Flow

```mermaid
flowchart TD
  M["Customer Message"] --> S["sanitize_for_llm()"]
  S --> C["classify_customer_message() (v2)"]
  C -->|"human_requested / refund_approval / complaint / damage"| E["create_or_get_escalation_ticket()"]
  C -->|"order_tracking / refund_status / return_check"| T["Owner-Scoped DB Tool + Deterministic Policy"]
  C -->|"policy / faq / product_info"| R["Hybrid RAG (pgvector + tsvector + rerank)"]
  R -->|"No relevant chunks"| E
  T -->|"is_damaged=true / review required"| E
  T --> V["validate_agent_reply() -> Persist Assistant Message"]
  R --> V
```

---

## 4. Startup & Verification Commands (Windows PowerShell)

```powershell
# 1. Start PostgreSQL (requires Docker Desktop running)
docker compose -f compose.supportiq.yaml up -d

# 2. Run migrations & start backend
Push-Location backend; ..\.venv\Scripts\python.exe -m alembic upgrade head; Pop-Location
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# 3. Run frontend dev server
Push-Location frontend; npm run dev; Pop-Location

# 4. Full-stack Docker Compose (DB + Backend + Frontend + Prometheus + Grafana)
docker compose -f compose.full.yaml up -d --build
```

**Accessible Local URLs:**
- Frontend: `http://127.0.0.1:5173`
- Backend API: `http://127.0.0.1:8000` (Swagger: `/docs`, Metrics: `/metrics`, Readiness: `/health/ready`)
- Prometheus: `http://127.0.0.1:9090`
- Grafana: `http://127.0.0.1:3000`
