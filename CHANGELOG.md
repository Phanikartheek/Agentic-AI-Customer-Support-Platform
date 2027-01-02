# Changelog

All notable changes to **SupportIQ** are documented in this file.

---

## [1.1.0] — Proposed Release Candidate (`fix/general-policy-routing` @ `e5883a0`)

### Security & Reliability Hardening (`AUD-001`–`AUD-007`, `BUG-014`)
- **Chat Rate Limiting (`AUD-001`):** Added configurable per-user sliding-window rate limiting (`20 req / 60s` default) on `POST /api/v1/conversations/{id}/messages`, returning `429` + `Retry-After` before message persistence or LLM calls.
- **Authenticated Metrics (`AUD-002`):** Secured `GET /metrics` with `METRICS_SCRAPE_TOKEN` Bearer auth (used by Prometheus) or Admin JWT (`401`/`403`).
- **Outage-Safe Authentication (`BUG-014`):** Added typed `ApiError`, explicit `SessionStatus` (`initializing`, `authenticated`, `unauthenticated`, `unavailable`), zero-trust cached role handling, and **Retry Session** / **Sign Out** recovery screen.
- **Concurrency & UI Guards (`AUD-003`, `AUD-004`, `AUD-006`):** Added `pg_advisory_xact_lock` on escalation ticket creation, `submittingRef` double-submit guards in `AgentDashboard`, and error/retry UI in `AdminDashboard`.
- **Dependency Auditing (`AUD-005`):** Added `pip-audit` to `.github/workflows/ci.yml` (`0` Python CVEs, `0` frontend `npm audit` vulnerabilities).

### AI, Business & UI Bug Fixes (`BUG-001`–`BUG-013`)
- **RAG & Citations (`BUG-002`, `BUG-003`, `BUG-004`):** Grounded synthesis (`support-rag-v1`), `0.85 * top_score` + `0.60` Jaccard citation deduplication, and deactivated duplicate demo Gift Wrapping FAQ in live DB.
- **Routing & Guardrails (`BUG-001`, `BUG-007`, `BUG-008`, `BUG-010`):** General policy routing priority over stale order context, status-first return rejection reasons, `ticket_status` intent with `TKT-*` extraction and stale-ticket non-reuse, and meaningless-input guard (`\`, `???`, whitespace).
- **Escalation Summary & Privacy (`BUG-005`, `BUG-006`, `BUG-009`, `BUG-011`, `BUG-012`, `BUG-013`):** Structured 6-section staff summary (`support-escalation-v1`), `CustomerTicketDetailResponse` omitting `ai_summary` for customers, persistent feedback + Nginx `no-store`, polished customer/agent ticket panels, and immediate sidebar `escalated` status update.

---

## [1.0.0] — Tagged Portfolio Release (`v1.0.0`)

- Completed **Modules 1–13**: Business discovery & feasibility, FastAPI foundation, PostgreSQL 16 + `pgvector` 16-table schema with Alembic migrations & composite ownership constraints, Argon2id + HS256 JWT + RBAC, synthetic data seeder, deterministic commerce/ticket APIs, Gemini + OpenRouter LLM gateway, Hybrid RAG, controlled support agent, React/TypeScript/Tailwind dashboards, Prometheus + Grafana, 5-service `compose.full.yaml`, Playwright E2E, and 3-job GitHub Actions CI.

### Known Limitations
- Local Docker portfolio scope (`127.0.0.1`); public cloud hosting is not provisioned.
- In-memory rate limiting is single-process and resets on restart (Redis needed for multi-worker scaling).
- External free-tier LLM quotas (`Gemini Free` / `OpenRouter :free`) limit real throughput to ~10 simulated demo users.
