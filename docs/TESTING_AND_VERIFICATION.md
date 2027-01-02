# SupportIQ — Testing & Verification Report

> **Branch:** `fix/general-policy-routing` | **Baseline Commit:** `e5883a0`
> **Scope:** Consolidated verification results across backend, frontend, E2E, AI acceptance, security, and CI.

---

## 1. Automated Regression Summary

| Suite | Command | Result | Notes |
|---|---|---|---|
| **Backend `pytest` (Full)** | `.\.venv\Scripts\python.exe -m pytest backend/tests -v -c backend/pyproject.toml` | **131 passed** (`0` failed, `0` skipped) | Includes offline unit tests + `@pytest.mark.postgres` integration tests on disposable DBs. |
| **Targeted AI Regression (Subset of 131)** | `pytest backend/tests/test_llm_providers.py backend/tests/test_agent_conversations_escalation.py backend/tests/test_rag.py backend/tests/test_conversations_escalation_postgres.py` | **46 passed** (`0` failed) | Subset of the 131 backend tests covering LLM gateway, RAG, agent, memory, and escalation. |
| **Frontend Vitest** | `Push-Location frontend; npm test` | **8 passed** (`0` failed) | Covers auth, outage recovery, RBAC redirects, customer/agent ticket panels, feedback, admin retry. |
| **Frontend Build** | `Push-Location frontend; npm run build` | **Passed** (`tsc -b && vite build`) | Zero TypeScript or Vite bundling errors. |
| **Playwright Full-Stack E2E** | `Push-Location frontend; npm run test:e2e` | **1 passed** (`19.9s`, Chromium) | End-to-end against live Docker stack: auth, RBAC, orders, returns, refunds, RAG, feedback, escalation, agent resolution, admin analytics. |
| **Lint & Schema Drift** | `ruff check`, `ruff format --check`, `alembic check`, `pip check`, `git diff --check` | **All passed** | `0` Ruff errors, `0` Alembic drift, `0` broken requirements. |
| **Vulnerability Scans** | `pip-audit -r backend/requirements.txt`, `npm audit` | **0 CVEs / 0 vulnerabilities** | `pip-audit` also enforced in GitHub Actions `backend-quality`. |

---

## 2. GitHub Actions CI (`ci.yml`)

Latest verified run on commit `e5883a0f70ca375335ceeed2be82444e9c37365e`:
- **Run URL:** `https://github.com/Phanikartheek/Agentic-AI-Customer-Support-Platform/actions/runs/53242237755`
- **Jobs:** `frontend-quality` (**success**), `backend-quality` (**success**, includes `pip-audit`), `backend-postgres-integration` (**success**).

---

## 3. Targeted Acceptance & Concurrency Verification

### AI Acceptance Scenarios (`AI-01` through `AI-12`)
- **AI-01 (Order tracking across 4 statuses):** **PASS** (Mocked LLM + disposable PostgreSQL — `delivered`, `shipped`, `processing`, `cancelled`).
- **AI-02 (Return eligibility & status-first reasons):** **PASS** (Deterministic `policy.return_check` + PostgreSQL).
- **AI-03 (Refund tracking across approved/completed/rejected/unknown):** **PASS** (Mocked LLM + disposable PostgreSQL, 5–7 business-day ETA verified).
- **AI-04 (Question-specific RAG & citation filtering):** **PASS** (Mocked LLM + PostgreSQL/offline reranker).
- **AI-05 (Multi-document RAG citations):** **PASS** (Mocked LLM + disposable PostgreSQL — cited both `ShopEase Return Policy` and `ShopEase Refund and Settlement Policy` with zero irrelevant citations).
- **AI-06 (Conversation memory & stale ticket non-reuse):** **PASS** (Deterministic + disposable PostgreSQL).
- **AI-07 (Unsupported queries escalate honestly):** **PASS** (Mocked LLM + disposable PostgreSQL).
- **AI-08 (Prompt injection resistance in message & KB):** **PASS** (Mocked LLM + `validate_agent_reply` + disposable PostgreSQL).
- **AI-09 (Cross-customer isolation):** **PASS** (Chatbot generic not-found + API `404` + 10-user concurrency).
- **AI-10 (Gemini/OpenRouter fallback, timeouts, malformed JSON):** **PASS** (Mocked HTTP transports; live Gemini 15/15 and OpenRouter 15/15 benchmarks were executed in Module 3.3 prior to this run).
- **AI-11 (Escalation summary, privacy, duplicate prevention):** **PASS** (Staff 6-section summary, customer `ai_summary` omitted, 5-way concurrent escalation -> `1` ticket).
- **AI-12 (Meaningless input guard):** **PASS** (`"\\"`, `"   "`, `"???"` -> `0` tickets, `0` `AIExecutionLog` rows).

### Chat Rate Limiting (`AUD-001`, 8/8 Criteria)
Verified with mocked LLM (`_CountingMockLLM`) on disposable PostgreSQL using default `20 req / 60s` settings:
- First 20 requests -> `200`; 21st request -> `429` with `Retry-After: 57`; rejected request created `0` messages, `0` tickets, `0` `ai_execution_logs`, and `0` LLM calls; second customer returned `200`; window expiry recovered to `200`; unauthenticated (`401`) and cross-customer (`404`) checks remained enforced.

### Concurrency & Live Outage Verification
- **10-User Mocked Concurrency:** 10 concurrent customers received strictly isolated order replies (`200 OK`); 5 concurrent escalations on one conversation created exactly `1` ticket (`pg_advisory_xact_lock`).
- **Live Docker Outage Recovery (`BUG-014`):** Playwright stopped `supportiq-backend-1`, refreshed `/admin`, `/customer`, and `/agent` (verifying `tokenPreserved: true` and outage recovery screen), restarted `supportiq-backend-1`, and verified **Retry Session** restored each dashboard without re-login.

---

## 4. Tracked Bug Fixes Verified (14/14)

`BUG-001` (General policy vs order context), `BUG-002`/`BUG-003`/`BUG-004` (Grounded RAG synthesis, relevance thresholds & citation precision), `BUG-005`/`BUG-006` (Structured escalation summary & customer privacy), `BUG-007` (Status-first return rejection reasons), `BUG-008` (`ticket_status` intent & stale ticket clarification), `BUG-009` (Feedback persistence & Nginx caching), `BUG-010` (Meaningless-input guard), `BUG-011` (Customer ticket panel polish), `BUG-012` (Agent 6-section summary formatting), `BUG-013` (Immediate sidebar `escalated` status update), `BUG-014` (Outage-safe session recovery).

---

## 5. Remaining Coverage & Release Limitations
- **Mocked vs. Live LLM Throughput:** The 10-user concurrency test and `AI-01`–`AI-12` regression runs in this release used **mocked LLM providers** to avoid exhausting free-tier Gemini/OpenRouter quotas; latest live-provider throughput has not been established.
- **Rate-Limiting Scope:** `test_chat_rate_limiting_postgres` in `pytest` uses a fast `2 req / 3s` override (while `20 / 60s` was verified via targeted acceptance script). In-memory sliding-window rate limiting remains single-process and resets on restart.
- **Security Boundaries:** Prompt injection and hallucination mitigations reduce risk but are **not absolute guarantees**.
- **Synthetic Data & Deployment Scope:** All analytics and demo metrics come from **synthetic data** (not real customer performance metrics). Public cloud deployment has **not** been completed; `compose.full.yaml` is scoped to local Docker (`127.0.0.1`).
