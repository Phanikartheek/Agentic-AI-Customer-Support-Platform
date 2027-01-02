# SupportIQ — Project Progress Tracker

> **Current Status:** Modules 1–13, `BUG-001`–`BUG-014`, and `v1.1.0` security/reliability hardening complete on `fix/general-policy-routing` (`e5883a0`).
> **Historical Record:** Sections below preserve chronological module-by-module progress; see [CHANGELOG.md](./CHANGELOG.md) and [docs/TESTING_AND_VERIFICATION.md](./docs/TESTING_AND_VERIFICATION.md) for the consolidated `v1.1.0` verification summary.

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

## Completed Tasks (Module 2.3.2 — RBAC & Resource Ownership)
- [x] Implemented centralized deny-by-default role & permission matrix (`backend/app/core/permissions.py`)
- [x] Implemented idempotent reference role seeding (`customer`, `agent`, `admin`), owner-scoped queries (including nested resources), and isolated denial audit logging (`backend/app/services/authorization_service.py`, `audit_service.py`)
- [x] Implemented reusable FastAPI dependencies (`require_roles`, `require_permissions`, `require_customer`, `require_agent_or_admin`, `require_admin`, `require_resource_owner`, `require_owner_or_allowed_roles`)
- [x] Created [docs/MODULE_2_3_2_RBAC.md](./docs/MODULE_2_3_2_RBAC.md) and verified 53/53 `pytest` tests, `ruff check`, `ruff format --check`, `pip check`, and `alembic check`

## Completed Tasks (Module 2.3.3 Phase A — Synthetic Data & Authorization Polish)
- [x] Added owner-scoped `order_number`/`refund_number` lookups, strict `require_customer_resource_owner`, and unknown-role denial
- [x] Implemented `backend/app/seeding/` (`small`, `standard`, `large` profiles, `seed=42`, `Faker("en_IN")`, 13 deterministic demo scenarios, `validators.py`, `backend/scripts/seed_data.py` CLI)
- [x] Verified `--dry-run`, idempotent `standard` population (`5,000` orders, `12,487` items, `750` refunds, `2,000` conversations, `10,249` messages, `500` tickets, `1,833` ticket messages, `1,000` feedback), and `--validate-only`
- [x] Created [docs/MODULE_2_3_3_SYNTHETIC_DATA.md](./docs/MODULE_2_3_3_SYNTHETIC_DATA.md) and verified 57/57 `pytest` tests, `ruff check`, `ruff format --check`, `pip check`, and `alembic check`
- [x] Created [docs/MODULE_2_2_DATABASE_SETUP.md](./docs/MODULE_2_2_DATABASE_SETUP.md)

## Module 2.3.3 Phase B

- [x] Implemented [eight business endpoints](docs/MODULE_2_3_3_BUSINESS_APIS.md) with customer ownership checks and staff ticket resolution.
- [x] Added explicit Pydantic v2 OpenAPI response schemas (`backend/app/schemas/business.py`), UTC normalization in `policy.py`, and eager `business_limiter` initialization.
- [x] Verified `30/30` strictly read-only live API checks via `backend/scripts/verify_business_apis.py` (loopback-only, redirect-disabled, ticket mutations blocked on dev DB) and all positive/negative ticket reply/resolution/concurrency tests against an isolated Uvicorn + disposable PostgreSQL DB (`70/70` `pytest` passing, consistent `ruff check` & `ruff format --check`). Documented in [docs/MODULE_2_3_3_LIVE_API_VERIFICATION.md](./docs/MODULE_2_3_3_LIVE_API_VERIFICATION.md).

## Module 3.1 & 3.2 — LLM Gateway & Live Provider Integration

- [x] Implemented typed intent classification gateway (`backend/app/llm/gateway.py`) with 7 intents, 3 risk flags, and bounded fallback (`8/8` gateway tests).
- [x] Implemented async `GeminiProvider` (`gemini-3.8-flash`) and `OpenRouterProvider` (`openrouter/free` / `*:free` enforced) with `SecretStr` config, `sanitize_for_llm()`, FastAPI `aclose()` cleanup, and `AIExecutionLog` telemetry (`95/95` `pytest` passing, `ruff check` & `ruff format --check` passing).
- [x] Verified live Gemini (`gemini-3.1-flash-lite`: `15/15` PASS, `0` failed, exit `0`) and live OpenRouter (`openrouter/free`: `11/15` PASS, `4` failed, exit `1`) across all 15 English, Telugu, and Romanized Telugu cases, plus `97/97` `pytest` passing. Documented in [docs/MODULE_3_2_LLM_PROVIDER_INTEGRATION.md](./docs/MODULE_3_2_LLM_PROVIDER_INTEGRATION.md) and [docs/MODULE_3_2_LIVE_LLM_VERIFICATION.md](./docs/MODULE_3_2_LIVE_LLM_VERIFICATION.md).

## Module 3.3 — Reliability, Timeouts & OpenRouter Optimization

- [x] Aligned default `GEMINI_MODEL_ID=gemini-3.1-flash-lite`, enforced `4s` / `6s` / `10s` wall-clock timeouts, bumped prompt to `support-intent-v2`, and added `OPENROUTER_MAX_TOKENS=256` + `OPENROUTER_DISABLE_REASONING=true` (OpenRouter max latency reduced from `146,428 ms` to `2,587 ms`, pass rate improved `11/15` -> `14/15`).
- [x] Added separated metric denominators (`intent_total=12`, `human_review_total=15`, `risk_flag_total=3`, latency percentiles, `timeout_rate`) and documented before-and-after results in [docs/MODULE_3_3_LLM_RELIABILITY.md](./docs/MODULE_3_3_LLM_RELIABILITY.md).

## Pending tasks
- [x] **Module 4:** RAG ingestion, versioning, `pgvector` + FTS hybrid retrieval, reranking & 16-case evaluation (`Hit Rate@3=1.0`, `MRR=0.9688`)
- [x] **Module 5:** Controlled agentic AI orchestration (`entities.py`, `tools.py`, `workflow.py`)
- [x] **Module 6:** Multi-turn conversation memory & 1–5 feedback APIs (`conversations.py`)
- [x] **Module 7:** Human-in-the-loop escalation service (`escalation_service.py`)
- [x] **Module 8:** React 19 + TypeScript + Tailwind frontend (`3/3` Vitest passing, `vite build` passing)
- [x] **Module 9:** Prometheus `/metrics`, Admin analytics & AI logs (`admin.py`, `monitoring/`)
- [x] **Modules 10–13:** Dockerfiles, `compose.full.yaml`, `.github/workflows/ci.yml`, 10-user load test (`50/50` requests, `0%` errors, `5.04 RPS`), and consolidated documentation (`MASTER_PROJECT_GUIDE.md`, `AI_ASSISTED_AUDIT_AND_ROADMAP.md`, `ZERO_TO_HERO_LEARNING_AND_INTERVIEWS.md`)
- [x] **Modules 5–7 PostgreSQL Integration:** Verified end-to-end RAG chat, multi-turn order/return/refund tools, `Feedback (-1, 1)` constraint alignment, cross-customer `404` isolation, duplicate-safe ticket escalation, and agent resolution against live PostgreSQL (`113/113` `pytest` passing, `30/30` live smoke checks passing).
- [x] **Modules 8–13 Integration Verification & Hardening:**
  - Aligned `frontend/src/lib/types.ts`, `CustomerDashboard.tsx`, and `AgentDashboard.tsx` with backend schemas (`ticket_id`, `replies`, `order_item_id`, `name`, `ordered_at`) and added frontend regression tests (`4/4` Vitest passing, `tsc -b && vite build` passing).
  - Added PostgreSQL integration tests for `GET /api/v1/admin/analytics` (empty DB `None` rates, seeded counts/rates, non-admin `403`, `/metrics` secret-safety) and RAG/agent reliability tests (`min_score=0.15` stop-word gating, prompt-injection & unverified ID blocking) -> `116/116` `pytest` passing (`70` offline + `46` `@pytest.mark.postgres`), `ruff check` & `ruff format --check` passing, `pip check` passing, `alembic check` passing (`0` drift).
  - Verified full containerized stack (`docker compose -f compose.full.yaml up -d --build`): `db`, `backend`, `frontend`, `prometheus`, and `grafana` up, `backend` `/health/ready` (`database: connected`), `frontend` Nginx proxy `/api/v1/health` (`200`), Prometheus `supportiq-backend` target `up`, Grafana `Prometheus` datasource provisioned (`401` when unauthenticated), restart persistence verified, and `30/30` live API checks passing.
- [x] **Final End-to-End & Release Readiness Verification:**
  - **Playwright Browser E2E:** Installed `@playwright/test` + Chromium (`frontend/playwright.config.ts`, `frontend/e2e/supportiq.spec.ts`); `1/1` full-stack E2E suite passed (`0` 5xx errors) covering registration, invalid login, RBAC, Maya orders/return check/refunds, RAG AI Assistant chat, `+1`/`-1` feedback, refresh persistence, human escalation/ticket creation, Arjun cross-customer isolation, Priya agent reply/resolution, Maya ticket visibility, and Marcus admin analytics.
  - **Live LLM Providers:** `verify_llm_gateway.py --live --provider gemini` (`15/15` PASS, `intent_accuracy=1.0`, `avg_latency_ms=524.13`) and `--provider openrouter` (`15/15` PASS, `intent_accuracy=1.0`, `avg_latency_ms=875.13`); ingested 6 ShopEase KB docs via `gemini-embedding-001` (`201` x 6), verified live RAG citations (`ShopEase Return Policy` v1, score `0.6949`), `AIExecutionLog` persistence, and fault-injected primary outage -> live OpenRouter fallback.
  - **CI & Test Markers:** Registered `postgres` marker in `backend/pyproject.toml` (`70` offline, `46` `postgres`) and updated `.github/workflows/ci.yml` with separate offline (`-m "not postgres"`) and `pgvector/pgvector:pg16` (`-m postgres`) jobs.
  - **Security & Load Baseline:** Upgraded `vitest@^5.1.2` + `jsdom@^31.3.0` (`npm audit` -> `0` vulnerabilities; `pip-audit -r backend/requirements.txt` -> `0` vulnerabilities); ramped load test (`2 -> 5 -> 10` concurrency) recorded `0%` errors at `2` (`93.67 RPS`, `p50=15.49ms`) & `5` (`117.32 RPS`, `p50=34.54ms`), and `4%` (`2/50` HTTP `429` rate-limited after `85` rapid requests; `0` 5xx errors) at `10` (`123.18 RPS`, `p50=75.32ms`, `p95=108.55ms`).
- [x] **Main Branch Merge & `v1.0.0` Portfolio Release:**
  - Merged PR #4 (`3a69f45`) and PR #5 (`0f95b78`) into `main`.
  - Resolved PostgreSQL CI ticket persistence race (`backend/app/api/v1/business.py` `append_message` now calls `await db.commit()` before returning HTTP `201`/`200`, rather than relying on FastAPI's post-`yield` `get_db` cleanup; `backend/app/db/session.py` guards `commit()`/`rollback()` with `session.in_transaction()`).
  - Verified post-merge on `main`: `3/3` GitHub Actions CI jobs passing, `116/116` `pytest`, `4/4` Vitest, `tsc -b && vite build`, `30/30` live API checks against rebuilt Docker containers (`5/5` healthy/up), and tagged `v1.0.0` (locally verified portfolio release; AWS deployment pending).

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
- AI integration, RAG, frontend, and full-app Docker Compose remain pending.
- Log redaction uses pattern matching (`password`, `token`, `api_key`, `cookie`, `Bearer`, `AIza...`, `sk-...`) and omits query strings/headers, but unstructured secrets logged without key/prefix markers cannot be guaranteed 100% caught—developers must avoid logging raw payloads.

---

## Next Implementation Step
Begin Module 4 (RAG ingestion & `pgvector` retrieval), or run `verify_llm_gateway.py --live` once free-tier API keys are configured locally.
