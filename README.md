# SupportIQ — Agentic AI Customer Support Platform

> **Release Status:** **v1.0.0** tagged (`SupportIQ v1.0.0 — Locally Verified Portfolio Release`); **v1.1.0** release candidate ready on `fix/general-policy-routing` (Local Docker Portfolio Release; public cloud deployment is not provisioned).
> **Fictional Business Context:** ShopEase E-Commerce (10,000 fictional daily support requests; MVP demo scoped to **10 simulated concurrent users** on free-tier infrastructure using **100% synthetic data**).

---

## Overview & Business Problem

ShopEase's fictional support operation handles high volumes of repetitive inquiries (order tracking, refund status, return eligibility, shipping, and policy FAQs) alongside complex complaints and damaged-item claims that require human judgment. SupportIQ pairs deterministic PostgreSQL-backed business tools with a controlled AI agent and hybrid RAG pipeline so customers get fast, grounded answers while high-risk or unsupported requests escalate safely to human agents.

### Implemented & Verified Capabilities
- **Authentication, RBAC & Outage-Safe Sessions:** Argon2id password hashing, HS256 JWTs, role-based access control (`customer`, `agent`, `admin`), composite PostgreSQL ownership constraints, and outage-safe frontend session recovery (`Retry Session` preserves valid tokens during temporary backend outages).
- **Deterministic Business Core:** Owner-scoped order tracking, refund status with 5–7 business-day settlement ETAs, and status-first category return eligibility (14d default/clothing/footwear, 7d electronics/books, non-returnable digital, damaged items flagged for human review).
- **Hybrid RAG & Knowledge Management:** Document versioning, SHA-256 deduplication, `tsvector` + `pgvector` hybrid retrieval (`min_score=0.15`), Jaccard citation deduplication (`0.85 * top_score`, `>= 0.60` overlap removal), and grounded synthesis (`support-rag-v1`).
- **LLM Gateway & Controlled Agent:** Primary `gemini-3.1-flash-lite` + fallback `openrouter/free` with `4s` / `6s` / `10s` wall-clock timeouts, PII sanitization, `AIExecutionLog` telemetry, deterministic output validation (`ORD-*`, `REF-*`, `TKT-*`), meaningless-input guard, multi-turn memory, and `pg_advisory_xact_lock`-serialized human escalation (`support-escalation-v1`).
- **Role-Based Portals & Privacy:** React 19 + TypeScript + Tailwind CSS portals for Customers (AI Assistant, Orders, Refunds, Tickets, `+1`/`-1` feedback), Agents (queue filters, duplicate-submit-guarded reply/resolve, structured 6-section `Staff Only` summaries), and Admins (analytics, KB ingestion, users, AI logs, error/retry states). `CustomerTicketDetailResponse` excludes `ai_summary` from customer API responses.
- **Observability & Containerization:** Bearer-authenticated `/metrics` (`METRICS_SCRAPE_TOKEN` or Admin JWT), Prometheus (`127.0.0.1:9090`), Grafana (`127.0.0.1:3000`), 5-service `compose.full.yaml`, and 3-job GitHub Actions CI (`frontend-quality`, `backend-quality` with `pip-audit`, `backend-postgres-integration`).

---

## High-Level Architecture

```mermaid
flowchart LR
    User["Browser (Customer / Agent / Admin)"] --> Nginx["Frontend Nginx (:5173)\nReact 19 + TS + Tailwind"]
    Nginx --> API["FastAPI Backend (:8000)\nAuth, Rate Limit, Business, Agent, RAG"]
    API --> DB[("PostgreSQL 16 + pgvector (:5433)\n16 Tables + Composite Ownership")]
    API --> LLM["LLM Gateway\nGemini Free -> OpenRouter :free"]
    Prom["Prometheus (:9090)"] -->|Bearer Token /metrics| API
    Graf["Grafana (:3000)"] --> Prom
```

---

## Technology Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.x (`asyncpg`), Alembic, Argon2id (`pwdlib`), PyJWT
- **Database:** PostgreSQL 16 + `pgvector`
- **AI Layer:** Google Gemini Free API (`gemini-3.1-flash-lite`, `gemini-embedding-001`), OpenRouter free models (`openrouter/free`), CPU hybrid reranker, deterministic Python agent workflow
- **Frontend:** React 19, TypeScript, Tailwind CSS v4, Vite, Vitest v5, Playwright
- **DevOps & Quality:** Docker Compose, GitHub Actions, Ruff, `pip-audit`, `npm audit`, Prometheus, Grafana

---

## Local Setup & Startup (Windows PowerShell)

### 1. Environment Variables
Copy `.env.example` to `.env` and populate your own local secrets (never commit `.env`):
- **Core & Auth:** `APP_ENV`, `APP_DEBUG`, `CORS_ORIGINS`, `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `AUTH_RATE_LIMIT_REQUESTS`, `CHAT_RATE_LIMIT_REQUESTS`
- **Database:** `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `DATABASE_URL`
- **LLM Providers:** `LLM_ENABLED`, `LLM_PRIMARY_PROVIDER`, `LLM_FALLBACK_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_MODEL_ID`, `GEMINI_EMBEDDING_MODEL_ID`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL_ID`
- **Observability & Demo Accounts:** `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`, `METRICS_SCRAPE_TOKEN`, `DEMO_CUSTOMER_PASSWORD`, `DEMO_AGENT_PASSWORD`, `DEMO_ADMIN_PASSWORD`

### 2. Run Full Stack with Docker Compose
```powershell
docker compose --env-file .env -f compose.full.yaml up -d --build
docker compose --env-file .env -f compose.full.yaml ps
```

### 3. Local Backend & Testing Commands
```powershell
# Backend virtual environment & checks
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pip_audit -r backend\requirements.txt
.\.venv\Scripts\python.exe -m ruff check backend --config backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff format --check backend
.\.venv\Scripts\python.exe -m pytest -v backend\tests -c backend\pyproject.toml

# Frontend unit tests, production build, and Playwright E2E
Push-Location frontend; npm test; npm run build; npm run test:e2e; npm audit; Pop-Location
```

Local URLs:
- Frontend UI: `http://127.0.0.1:5173/` (or `http://localhost:5173/`)
- Backend API & Swagger: `http://127.0.0.1:8000/docs` (`app_env` in `local`/`dev`/`test`)
- Health & Readiness: `http://127.0.0.1:8000/health` and `/health/ready`
- Prometheus & Grafana: `http://127.0.0.1:9090/` and `http://127.0.0.1:3000/`

---

## Documentation Index

| Document | Purpose |
|---|---|
| [BUSINESS_PROBLEM.md](./docs/BUSINESS_PROBLEM.md) | Business discovery, ShopEase context, pain points, rules, KPIs |
| [AI_FEASIBILITY.md](./docs/AI_FEASIBILITY.md) | Technical/economic feasibility, token math, provider verification |
| [PRD.md](./docs/PRD.md) | Product requirements, user stories, MoSCoW, acceptance criteria |
| [HLD.md](./docs/HLD.md) | High-level system architecture & component interactions |
| [LLD.md](./docs/LLD.md) | Actual folder layout, service interfaces, auth, agent & ticket lifecycles |
| [DATABASE_DESIGN.md](./docs/DATABASE_DESIGN.md) | 16 PostgreSQL + `pgvector` tables, constraints, triggers, migrations |
| [API_CONTRACTS.md](./docs/API_CONTRACTS.md) | Implemented REST endpoints (`/api/v1/*`), schemas, errors, rate limits |
| [AI_ARCHITECTURE.md](./docs/AI_ARCHITECTURE.md) | LLM gateway, RAG pipeline, agent workflow, guardrails, validation |
| [SECURITY.md](./docs/SECURITY.md) | Auth, RBAC, isolation, rate limits, outage recovery, `/metrics` auth |
| [TESTING_AND_VERIFICATION.md](./docs/TESTING_AND_VERIFICATION.md) | Full test suite, AI-01–AI-12 acceptance, AUD-001, concurrency & CI report |
| [DEVOPS_PLAN.md](./docs/DEVOPS_PLAN.md) | Local Docker Compose deployment, DB init, monitoring & troubleshooting |
| [USER_GUIDE.md](./docs/USER_GUIDE.md) | Customer, Agent, and Admin portal workflows & outage recovery |
| [CHANGELOG.md](./CHANGELOG.md) | Modules 1–13, BUG-001–BUG-014 fixes, AUD-001–AUD-007 & release history |
| [PROGRESS.md](./PROGRESS.md) | Module tracking & verification milestones |

---

## Security & Deployment Limitations
- **Portfolio / Demo Release Scope:** SupportIQ is a production-oriented portfolio and demo release (`compose.full.yaml` bound to `127.0.0.1`). Public cloud hosting is not provisioned in this repository.
- **Free-Tier LLM Quotas vs. Simulated Load:** Gemini Free API and OpenRouter `:free` (`50 RPD` / `20 RPM` uncredited) cannot sustain 10,000 daily production requests; local demo capacity is scoped to **10 simulated concurrent users** (verified concurrently with mocked LLM providers; real external provider throughput remains bounded by free-tier RPM/RPD quotas).
- **Authenticated Monitoring:** `/metrics` requires `METRICS_SCRAPE_TOKEN` Bearer authentication or an Admin JWT; Prometheus (`127.0.0.1:9090`) and Grafana (`127.0.0.1:3000`) are bound to loopback for local observability.
- **Single-Worker Rate Limiting:** In-memory sliding-window rate limiting (`60 req/min` business APIs, `20 req/min` per-user AI chat, `10 req/min` per-IP auth) is single-process and resets on restart; replace with Redis-backed rate limiting before scaling to multiple Uvicorn workers.
