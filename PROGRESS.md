# SupportIQ — Project Progress Tracker

> **Current Module:** Module 2.3.1 — Authentication & JWT *(Complete)*
> **Application Implementation Status:** **Module 2.3.1 Complete** (FastAPI foundation, Docker PostgreSQL 16.16 + pgvector 1.0.0, 16 ORM models & Alembic migrations, customer registration/login/me JWT endpoints with non-blocking Argon2 hashing, concurrent registration conflict handling, full JWT claim validation, audit logging, bucket-evicting rate limiting, and 48/48 pytest passing). Full RBAC, deterministic commerce services, AI/RAG, Frontend, and full-app Docker Compose remain pending.

---

## Completed Tasks (Module 1)
- [x] Inspected repository and reviewed initial discovery documents
- [x] Updated [docs/BUSINESS_PROBLEM.md](./docs/BUSINESS_PROBLEM.md) with finalized business rules and corrections
- [x] Updated [docs/AI_FEASIBILITY.md](./docs/AI_FEASIBILITY.md) with verified provider rules (`2026-12-26`), token estimates, and stack alignment
- [x] Created [docs/PRD.md](./docs/PRD.md)
- [x] Created [docs/HLD.md](./docs/HLD.md)
- [x] Created [docs/LLD.md](./docs/LLD.md)
- [x] Created [docs/DATABASE_DESIGN.md](./docs/DATABASE_DESIGN.md) (16 tables + Mermaid ER diagram)
- [x] Created [docs/API_CONTRACTS.md](./docs/API_CONTRACTS.md)
- [x] Created [docs/AI_ARCHITECTURE.md](./docs/AI_ARCHITECTURE.md)
- [x] Created [docs/AI_EVALUATION.md](./docs/AI_EVALUATION.md)
- [x] Created [docs/SECURITY.md](./docs/SECURITY.md)
- [x] Created [docs/DEVOPS_PLAN.md](./docs/DEVOPS_PLAN.md)
- [x] Created [docs/TECHNICAL_DECISIONS.md](./docs/TECHNICAL_DECISIONS.md)
- [x] Created [docs/ROADMAP.md](./docs/ROADMAP.md)
- [x] Created [docs/LEARNING_GUIDE.md](./docs/LEARNING_GUIDE.md)
- [x] Created [README.md](./README.md), [PROGRESS.md](./PROGRESS.md), [.gitignore](./.gitignore), and [.env.example](./.env.example)

---

## Completed Tasks (Module 2.1 — Backend Foundation)
- [x] Created Python 3.13.13 virtual environment at `.venv` and pinned `backend/requirements.txt` & `backend/requirements-dev.txt` (`pip check` passed)
- [x] Implemented FastAPI application factory (`backend/app/main.py`) with restricted CORS and Swagger docs
- [x] Implemented Pydantic Settings configuration (`backend/app/core/config.py`) with `app_debug=False` default
- [x] Implemented structured JSON logging (`backend/app/core/logging.py`) and `X-Request-ID` + duration middleware (`backend/app/core/middleware.py`)
- [x] Implemented safe exception handlers (`backend/app/core/exceptions.py`) without stack traces or secret exposure
- [x] Implemented `GET /health` and `GET /api/v1/health` liveness endpoints
- [x] Verified 8/8 `pytest` tests, `ruff check`, `ruff format --check`, and live `127.0.0.1:8000` endpoints

## Completed Tasks (Module 2.1.1 — Code Review Corrections)
- [x] Extracted shared `build_health_response()` helper to eliminate duplicate health response logic
- [x] Added regex-based secret redaction (`Bearer`, `password`, `token`, `api_key`, `cookie`, `AIza...`, `sk-...`) to structured JSON logging and excluded query strings/headers from request logs
- [x] Updated `http_exception_handler` to preserve standard HTTP headers (`WWW-Authenticate`, `Allow`, `Retry-After`) alongside `X-Request-ID`
- [x] Added Pydantic `model_validator` rejecting `APP_ENV=production` with `APP_DEBUG=true`, and verified `/docs`, `/redoc`, `/openapi.json` return `404` in production
- [x] Restricted incoming `X-Request-ID` to `^[A-Za-z0-9._-]{1,64}$` (replacing invalid/unsafe values with UUID4)
- [x] Verified Starlette 1.11.2 `TestClient` migration to `httpx2==2.18.2` (`0` warnings, `20/20` pytest passing)

## Completed Tasks (Module 2.2 — Database Infrastructure & Migrations)
- [x] Verified Docker Desktop `supportiq-db-1` (PostgreSQL 16.16 + `pgvector` 1.0.0), volume persistence across container recreation, and removed temporary `persistence_test` table
- [x] Integrated SQLAlchemy 2.1 (`asyncpg`), connection pooling, `get_db()` session lifecycle, and `SELECT 1` readiness checks (`/health/ready`, `/api/v1/health/ready`)
- [x] Implemented all 16 documented ORM models (`roles`, `users`, `products`, `orders`, `order_items`, `refunds`, `conversations`, `messages`, `tickets`, `ticket_messages`, `documents`, `document_chunks` with `tsvector` GIN, `embeddings` with `Vector(768)` HNSW, `feedback`, `audit_logs`, `ai_execution_logs`)
- [x] Configured async Alembic, generated & applied initial migration (`57df5c18c613`), customer-ownership migration (`a6996798858e`), and message/conversation feedback-update guard migration (`d9a9976c452f`), verified zero schema drift (`alembic check`), and tested `upgrade -> downgrade -> upgrade` on isolated UUID-named disposable DBs
- [x] Verified 36/36 `pytest` tests passing (including cross-customer write/update negative tests & disposable DB safety guards), `ruff check`, `ruff format --check`, and `pip check`

## Completed Tasks (Module 2.3.1 — Authentication & JWT)
- [x] Installed `PyJWT==2.15.1`, `pwdlib[argon2]==0.4.2`, and `email-validator==2.4.0` in `.venv` (`pip check` passed)
- [x] Implemented Argon2id password hashing, JWT creation/validation, and Swagger `HTTPBearer` integration (`backend/app/core/security.py`)
- [x] Implemented sliding-window rate limiting (`backend/app/core/rate_limit.py`) and audit logging (`backend/app/services/audit_service.py`)
- [x] Implemented `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, and `GET /api/v1/auth/me` with default `customer` role assignment
- [x] Verified 48/48 `pytest` tests (including concurrent registration race, async executor responsiveness, malformed hash safety, full JWT claims, and rate-limiter bucket eviction), `ruff check`, `ruff format --check`, `pip check`, and `alembic check`
- [x] Created [docs/MODULE_2_3_1_AUTHENTICATION.md](./docs/MODULE_2_3_1_AUTHENTICATION.md) and verified live `Register -> Login -> /auth/me` + `/health/ready` smoke test
- [x] Created [docs/MODULE_2_2_DATABASE_SETUP.md](./docs/MODULE_2_2_DATABASE_SETUP.md)

- **Pending Tasks (Modules 2.3.2–10):**
- [ ] **Module 2.3.2:** Full RBAC enforcement, synthetic data seeding & deterministic order/refund/return-window services
- [ ] **Module 3:** LLM Gateway (Gemini Free + OpenRouter fallback + prompt versioning)
- [ ] **Module 4:** RAG ingestion & `pgvector` retrieval
- [ ] **Module 5:** Hybrid search (`tsvector` + `pgvector`) & CPU cross-encoder reranking
- [ ] **Module 6:** LangGraph controlled workflow & human escalation
- [ ] **Module 7:** Deterministic output validator & 100-case AI evaluation suite
- [ ] **Module 8:** React + TypeScript + Tailwind frontend & Playwright E2E
- [ ] **Module 9:** Docker Compose & GitHub Actions CI/CD
- [ ] **Module 10:** Prometheus, Grafana, and retention cleanup jobs

---

## Key Technical Decisions
- **Architecture:** Modular Monolith (Python 3.13.13 + FastAPI + LangGraph *(planned)*)
- **Database:** PostgreSQL 16 + `pgvector` (Alembic migrations, 16 tables)
- **AI Providers:** Gemini Free API (primary) + OpenRouter `:free` (fallback), `gemini-embedding-001` + CPU cross-encoder reranker
- **Frontend:** React + TypeScript + Tailwind CSS
- **Deployment:** Local Docker Compose + Prometheus + Grafana (no AWS, no Ollama, no paid APIs)

---

## Known Limitations
- Free-tier LLM APIs cannot sustain ShopEase's fictional 10,000 daily request volume; MVP is sized for **10 simulated concurrent demo users**.
- OpenRouter uncredited accounts are capped at **50 RPD** (`20 RPM`).
- Full multi-role RBAC enforcement, deterministic commerce services, AI/LLM integration, full RAG pipeline, frontend, and full-app Docker Compose remain pending for Module 2.3.2+. (DB constraints enforce write-time ownership integrity; read authorization & RBAC role guards will be completed in Module 2.3.2.)
- Log redaction uses pattern matching (`password`, `token`, `api_key`, `cookie`, `Bearer`, `AIza...`, `sk-...`) and omits query strings/headers, but unstructured secrets logged without key/prefix markers cannot be guaranteed 100% caught—developers must avoid logging raw payloads.

---

## Next Implementation Step
Begin **Module 2.3.2: RBAC Authorization, Synthetic Seeding & Deterministic Business Core** by adding role-based access guards, synthetic seed scripts, and deterministic order/refund/return-window APIs.
