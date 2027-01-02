# SupportIQ — Agentic AI Customer Support Platform

> **Project Status:** **Modules 1–13 Complete & Locally Verified (Local Docker Release Candidate; Public Cloud Deployment Pending)** — Full-stack SupportIQ platform: FastAPI backend, PostgreSQL 16 + `pgvector`, JWT auth + RBAC, synthetic data seeder, 8 deterministic business APIs, Gemini + OpenRouter LLM gateway (`support-intent-v2`), Hybrid RAG + evaluation, controlled support agent, multi-turn conversation memory, human ticket escalation, Prometheus `/metrics` + Admin analytics, React/TypeScript/Tailwind frontend, Playwright E2E, full Docker Compose stack, and GitHub Actions CI.
> **Fictional Business Context:** ShopEase E-Commerce (10,000 fictional daily support requests; MVP demo scoped to **10 simulated concurrent users** on free-tier infrastructure using **100% synthetic data**).

---

## Overview

SupportIQ is an end-to-end AI engineering portfolio project demonstrating how to take an AI-powered customer support platform from business discovery and system design to evaluation, containerization, browser E2E testing, and observability.

### Implemented & Verified Capabilities
- **Authentication & RBAC:** Argon2id password hashing, HS256 JWTs, role-based access control (`customer`, `agent`, `admin`), and strict customer data isolation enforced in both FastAPI dependencies and PostgreSQL composite constraints.
- **Deterministic Business Core:** Order tracking, refund status (5–7 business day settlement), and category-specific return eligibility (14d default; Electronics/Books 7d; Clothing/Footwear 14d; Digital non-returnable; damaged items -> human review).
- **Hybrid RAG & Knowledge Management:** Document versioning, SHA-256 deduplication, `tsvector` + `pgvector` hybrid retrieval with stop-word filtering, CPU reranking (`min_score=0.15`), and source citations.
- **LLM Gateway & Controlled Agent:** Primary `gemini-3.1-flash-lite` + fallback `openrouter/free` with strict `4s` / `6s` / `10s` wall-clock timeouts, PII sanitization, `AIExecutionLog` telemetry, deterministic output validation (blocking unverified `ORD-*`/`REF-*` IDs), multi-turn memory, and human ticket escalation.
- **Frontend Dashboards:** React 19 + TypeScript + Tailwind CSS portals for Customers (AI Assistant, Orders, Refunds, Tickets, `+1`/`-1` feedback), Agents (queue filters, reply, resolve), and Admins (PostgreSQL analytics, knowledge ingestion, user management, AI logs).
- **Observability & Containerization:** Prometheus `/metrics`, Grafana (`401` when unauthenticated, Prometheus datasource provisioned), `compose.full.yaml` (5 services bound to `127.0.0.1`), and 3-job GitHub Actions CI (`frontend-quality`, `backend-quality`, `backend-postgres-integration`).

---

## Technology Stack

- **Backend:** Python 3.13 (tested on 3.13.13), FastAPI, Uvicorn, Pydantic v2, Pydantic Settings, SQLAlchemy 2.1 (`asyncpg`), Alembic
- **Database:** PostgreSQL 16 + `pgvector`
- **AI Layer:** Google Gemini Free API (`gemini-3.1-flash-lite`, `gemini-embedding-001`), OpenRouter free models (`openrouter/free`), CPU reranker, controlled stateful agent workflow
- **Frontend:** React 19, TypeScript, Tailwind CSS v4, Vite, Vitest v5, Playwright
- **Testing & Observability:** Pytest (`postgres` & offline markers), Ruff, Prometheus, Grafana, Docker Compose, GitHub Actions
- **Constraints:** No Ollama, no paid APIs, no mandatory GPU, synthetic data only. Public cloud (AWS) deployment is planned and not yet provisioned.

---

## Documentation Index

| Document | Purpose |
|---|---|
| [BUSINESS_PROBLEM.md](./docs/BUSINESS_PROBLEM.md) | Business discovery, ShopEase context, pain points, rules, KPIs |
| [AI_FEASIBILITY.md](./docs/AI_FEASIBILITY.md) | Technical/economic feasibility, token math, PoCs, provider verification |
| [PRD.md](./docs/PRD.md) | Product requirements, user stories, MoSCoW, acceptance criteria |
| [HLD.md](./docs/HLD.md) | High-level system architecture & component interactions |
| [LLD.md](./docs/LLD.md) | Module layout, service interfaces, auth & request lifecycles |
| [DATABASE_DESIGN.md](./docs/DATABASE_DESIGN.md) | 16 PostgreSQL + `pgvector` tables, ER diagram, retention rules |
| [API_CONTRACTS.md](./docs/API_CONTRACTS.md) | REST endpoints (`/api/v1/*`), schemas, errors, rate limits |
| [AI_ARCHITECTURE.md](./docs/AI_ARCHITECTURE.md) | LLM gateway, RAG pipeline, LangGraph, guardrails, validation |
| [AI_EVALUATION.md](./docs/AI_EVALUATION.md) | Planned 100-case golden dataset & RAG/AI evaluation metrics |
| [SECURITY.md](./docs/SECURITY.md) | Auth, RBAC, data isolation, prompt injection defense, fallbacks |
| [DEVOPS_PLAN.md](./docs/DEVOPS_PLAN.md) | Docker Compose, CI/CD, Prometheus/Grafana, backups, runbooks |
| [TECHNICAL_DECISIONS.md](./docs/TECHNICAL_DECISIONS.md) | Architecture & technology trade-off comparisons |
| [ROADMAP.md](./docs/ROADMAP.md) | 10-module self-paced implementation plan |
| [LEARNING_GUIDE.md](./docs/LEARNING_GUIDE.md) | Beginner-friendly explanations & interview prep |
| [MODULE_2_2_DATABASE_SETUP.md](./docs/MODULE_2_2_DATABASE_SETUP.md) | PostgreSQL, pgvector, SQLAlchemy & Alembic setup guide |
| [MODULE_2_3_1_AUTHENTICATION.md](./docs/MODULE_2_3_1_AUTHENTICATION.md) | Authentication, JWT lifecycle, rate limiting & audit logging |
| [MODULE_2_3_2_RBAC.md](./docs/MODULE_2_3_2_RBAC.md) | Centralized RBAC permission matrix & resource ownership authorization |
| [MODULE_2_3_3_SYNTHETIC_DATA.md](./docs/MODULE_2_3_3_SYNTHETIC_DATA.md) | Reproducible synthetic commerce & support data seeding guide |
| [MODULE_2_3_3_BUSINESS_APIS.md](./docs/MODULE_2_3_3_BUSINESS_APIS.md) | Deterministic commerce & ticket API overview |
| [MODULE_2_3_3_LIVE_API_VERIFICATION.md](./docs/MODULE_2_3_3_LIVE_API_VERIFICATION.md) | Live API verification report, schemas & regression fixes |
| [MODULE_3_2_LLM_PROVIDER_INTEGRATION.md](./docs/MODULE_3_2_LLM_PROVIDER_INTEGRATION.md) | Gemini & OpenRouter async adapters, sanitizer & telemetry |
| [MODULE_3_2_LIVE_LLM_VERIFICATION.md](./docs/MODULE_3_2_LIVE_LLM_VERIFICATION.md) | Live LLM verification script, 15-case benchmark & status |
| [MODULE_3_3_LLM_RELIABILITY.md](./docs/MODULE_3_3_LLM_RELIABILITY.md) | Strict timeouts, prompt v2, OpenRouter optimization & metrics |
| [PROGRESS.md](./PROGRESS.md) | Current module status, completed/pending tasks, next step |

---

## Local Backend Setup & Verification (Windows PowerShell)

```powershell
# 1. Create virtual environment (if not already created)
python -m venv .venv

# 2. Install runtime and development dependencies
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check

# 3. Run automated tests and Ruff checks
.\.venv\Scripts\python.exe -m pytest -v backend\tests -c backend\pyproject.toml
.\.venv\Scripts\python.exe -m pytest -m "not postgres" -v -c backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff check backend --config backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff format --check backend

# 4. Run the FastAPI server locally
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

## Full-Stack Docker, Frontend & E2E Commands

```powershell
# Start full 5-service stack (db, backend, frontend, prometheus, grafana)
docker compose -f compose.full.yaml up -d --build

# Frontend unit tests, TypeScript/Vite build, and Playwright E2E
Push-Location frontend; npm test; npm run build; npm run test:e2e; Pop-Location

# Live API smoke verification & LLM gateway verification
.\.venv\Scripts\python.exe backend\scripts\verify_business_apis.py --base-url http://127.0.0.1:8000
.\.venv\Scripts\python.exe backend\scripts\verify_llm_gateway.py --live --provider gemini
```

Local endpoints:
- `http://127.0.0.1:5173/` (Frontend UI)
- `http://127.0.0.1:8000/health` & `/health/ready`
- `http://127.0.0.1:8000/docs` & `/openapi.json`
- `http://127.0.0.1:9090/` (Prometheus) & `http://127.0.0.1:3000/` (Grafana)

## Security, Deployment Scope & Known Limitations
- **Portfolio / Demo Release Scope:** SupportIQ is a production-oriented portfolio and demo release (`compose.full.yaml` bound to `127.0.0.1`). Public cloud hosting is not provisioned in this repository.
- **Free-Tier LLM Quotas vs. Simulated Load:** Gemini Free API and OpenRouter `:free` (`50 RPD` / `20 RPM` uncredited) cannot sustain 10,000 daily production requests; local demo capacity is scoped to **10 simulated concurrent users** (verified concurrently with mocked LLM providers; real external provider throughput remains bounded by free-tier RPM/RPD quotas).
- **Authenticated Monitoring:** `/metrics` requires either `METRICS_SCRAPE_TOKEN` Bearer authentication (used by Prometheus in `compose.full.yaml`) or an Admin JWT. Prometheus (`127.0.0.1:9090`) and Grafana (`127.0.0.1:3000`) are bound to loopback for local observability; place behind private VPC/reverse-proxy auth before any public deployment.
- **Single-Worker Rate Limiting:** In-memory sliding-window rate limiting (`60 req/min` business APIs, `20 req/min` per-user AI chat, `10 req/min` per-IP auth) is single-process and resets on restart; replace with Redis-backed rate limiting before scaling to multiple Uvicorn workers.
