# SupportIQ — Security Architecture

> **Project:** SupportIQ — Agentic AI Customer Support Platform
> **Related Docs:** [API_CONTRACTS.md](./API_CONTRACTS.md) | [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md)

---

## 1. Authentication & Password Security

- **Password Hashing:** Argon2id (`pwdlib`) executed off the async event loop via `asyncio.to_thread`; malformed stored hashes fail safely (`401`).
- **JWT Lifecycle:** HS256/HS384/HS512 tokens via PyJWT requiring `sub`, `exp`, `iat`, `role`, and `jti`. `get_current_user` re-fetches `User` and `Role` from PostgreSQL on every request so deactivated users or role changes take effect immediately.
- **Production Guards:** `Settings.validate_production_safety` rejects `APP_ENV=production` when `APP_DEBUG=true` or `JWT_SECRET_KEY` is missing/weak (`< 32` chars or placeholder), and disables Swagger/ReDoc/OpenAPI endpoints.

---

## 2. RBAC, Data Isolation & Privacy

- **Centralized RBAC (`core/permissions.py`, `dependencies/authorization.py`):** Enforces `customer`, `agent`, and `admin` roles; unknown roles are denied by default.
- **Defense-in-Depth Ownership:** FastAPI dependencies scope queries by `user_id == current_user.id` (returning `404` for unauthorized orders, refunds, conversations, and tickets to prevent enumeration), backed by PostgreSQL composite foreign keys (`a6996798858e`) and feedback ownership triggers (`d9a9976c452f`).
- **Internal Summary Privacy:** `GET /api/v1/tickets/{id}` returns `CustomerTicketDetailResponse` (omitting `ai_summary` and `escalation_reason`) for customers and `TicketDetailResponse` (with `ai_summary`) for `agent`/`admin`.

---

## 3. Rate Limiting & Authenticated Monitoring

- **Sliding-Window Rate Limiters (`core/rate_limit.py`):**
  - Auth endpoints (`/auth/register`, `/auth/login`): `10 req/min` per IP.
  - AI chat (`POST /conversations/{id}/messages`): `20 req/min` per authenticated user (`chat:{user_id}`), enforced **before** message persistence or LLM calls, returning `429` + `Retry-After`.
  - Business endpoints: `60 req/min` per user/IP.
- **Metrics Authentication (`main.py`):** `GET /metrics` requires either `METRICS_SCRAPE_TOKEN` Bearer authentication (constant-time `hmac.compare_digest`, used by Prometheus) or an `admin` JWT (`401` unauthenticated, `403` non-admin). CORS is never used as an authorization mechanism.

---

## 4. Outage-Safe Frontend Session Handling

- **Typed Error Classification (`frontend/src/lib/api.ts`):** `ApiError` separates HTTP `401`, `403`, `429`, `5xx`, network failures, and `AbortError`. Only HTTP `401` clears `localStorage` credentials.
- **Zero-Trust Cached Role Handling (`AuthContext.tsx`, `ProtectedRoute.tsx`):** Cached `supportiq_user` is never trusted for dashboard access until `/api/v1/auth/me` succeeds. Network/`5xx` failures preserve `supportiq_token` and render a dedicated recovery screen (`Retry Session` / `Sign Out`) without mounting dashboards or redirecting to `/login`.

---

## 5. Secrets, Dependency Scanning & Known Limitations

- **Secrets:** `.env` is gitignored and untracked; `Settings` uses `SecretStr` (`repr=False`) and structured logging redacts secrets/tokens/cookies.
- **Vulnerability Scanning:** `pip-audit -r backend/requirements.txt` (`0` CVEs, enforced in GitHub CI) and `npm audit` (`0` vulnerabilities across 230 packages).
- **Known Security Limitations:**
  - In-memory rate limiters are single-process and reset on container restart (Redis required for multi-worker scaling).
  - Prompt injection and LLM hallucination risks are mitigated via guardrails and deterministic validation, not eliminated completely.
  - Local `compose.full.yaml` uses HTTP on `127.0.0.1`; TLS termination and private VPC isolation are required before public deployment.
