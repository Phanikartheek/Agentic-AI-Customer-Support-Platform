# Module 2.3.3 — Phase B Live API Verification & Hardening

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-2.3-auth-business-core`  
> **Verification Script:** [verify_business_apis.py](../backend/scripts/verify_business_apis.py)  
> **Related Docs:** [MODULE_2_3_3_BUSINESS_APIS.md](./MODULE_2_3_3_BUSINESS_APIS.md) | [API_CONTRACTS.md](./API_CONTRACTS.md) | [SECURITY.md](./SECURITY.md)

---

## 1. Business Objective & Existing Architecture

Verify end-to-end that SupportIQ's 8 deterministic commerce and ticket endpoints behave accurately against the `standard` synthetic PostgreSQL 16 + `pgvector` dataset (`5,000` orders, `12,487` items, `750` refunds, `500` tickets), enforce RBAC and customer ownership isolation, and expose accurate OpenAPI schemas without modifying production/development records.

---

## 2. Eight Verified Business Endpoints

| # | Endpoint | Method | Role(s) | Verification Status |
|---|---|---|---|---|
| 1 | `/api/v1/orders` | `GET` | `customer` | **Live API & Automated Verified** |
| 2 | `/api/v1/orders/{order_number}` | `GET` | `customer` (owner) | **Live API & Automated Verified** |
| 3 | `/api/v1/orders/{order_number}/return-check` | `POST` | `customer` (owner) | **Live API & Automated Verified** |
| 4 | `/api/v1/refunds/{refund_number}` | `GET` | `customer` (owner) | **Live API & Automated Verified** |
| 5 | `/api/v1/tickets` | `GET` | `customer` (own), `agent`/`admin` (queue) | **Live API & Automated Verified** |
| 6 | `/api/v1/tickets/{id}` | `GET` | `customer` (owner), `agent`/`admin` | **Live API & Automated Verified** |
| 7 | `/api/v1/tickets/{id}/replies` | `POST` | `customer` (owner), `agent`/`admin` | **Live Uvicorn + Disposable DB Verified (`201`, `409`)** |
| 8 | `/api/v1/tickets/{id}/resolve` | `PATCH` | `agent`/`admin` | **Live Uvicorn + Disposable DB Verified (`200`, `403`, `409`)** |

---

## 3. Authentication Flow, RBAC & Database Relationships

- **Auth Flow:** `POST /api/v1/auth/login` -> Argon2id verify -> `HS256` JWT (`sub`, `role`, `iat`, `exp`, `jti`) -> `get_current_user()` loads live `User` + `Role` from PostgreSQL on every request.
- **Matrix:** Customers access only own orders, refunds, and tickets (`404` on other customers' resources; `403` on `/resolve`). Agents and admins view/reply/resolve escalated tickets (`403` on customer-only `/orders` and `/refunds`).
- **Relationships:** `orders` -> `order_items` -> `products`; `refunds` -> `orders` (composite ownership FK); `tickets` -> `conversations` & `orders` (composite ownership FKs) -> `ticket_messages`.

---

## 4. Sanitized Request & Response Examples

- **Return Check Request:** `POST /api/v1/orders/ORD-DEMO-001/return-check` with `{"order_item_id": "<uuid>", "is_damaged": false}` -> `200`:
  `{"order_number": "ORD-DEMO-001", "category": "clothing", "window_days": 14, "days_since_delivery": 5, "eligible": true, "requires_human_review": false, "reason": "Item is within the 14-day return window."}`
- **Refund Status Response:** `GET /api/v1/refunds/REF-DEMO-001` -> `200`:
  `{"refund_number": "REF-DEMO-001", "status": "approved", "amount": "2598.00", "approved_at": "...", "expected_settlement_at": "...", "eta_from": "...", "eta_to": "..."}`

---

## 5. Deterministic Business Rules Verified

- **Return Eligibility (`backend/app/services/policy.py`):**
  - `electronics`, `books`: `7` days (inclusive UTC calendar days).
  - `clothing`, `footwear`, `other`: `14` days.
  - `digital` or `is_returnable=false`: `0` days (non-returnable).
  - `is_damaged=true`: `requires_human_review=true`, `eligible=false` (takes precedence; creates no return or ticket).
- **Refund ETA (`add_business_days`):** Advances Monday–Friday by 5 and 7 business days from `approved_at` for `approved`/`processing` refunds only (`None` for `requested`, `rejected`, `completed`). Public holidays are not modeled.
- **Ticket Lifecycle:** `open` / `in_progress` -> `resolved` under `SELECT ... FOR UPDATE` row lock; `resolution_note` is stored as a **customer-visible** `TicketMessage`. Resolved tickets reject further replies or re-resolution with `409 Conflict`.

---

## 6. Defects Discovered & Fixed

1. **Generic `-> dict` Responses in `business.py`:** Added explicit Pydantic v2 schemas in `backend/app/schemas/business.py` (`OrderDetailResponse`, `ReturnCheckResponse`, `RefundStatusResponse`, `TicketDetailResponse`, etc.) so `/openapi.json` and Swagger `/docs` expose typed contracts and responses are validated.
2. **Naive Datetime Timezone Assumption in `policy.py`:** Normalized naive `delivered` timestamps to `now.tzinfo` (UTC) instead of host local timezone.
3. **Lazy Business Rate Limiter Initialization:** Initialized `app.state.business_limiter` eagerly in `create_app()`.
4. **Local `.env` Formatting Corruption:** Removed an accidental prompt paste appended to `DEMO_CUSTOMER_PASSWORD` in local `.env` (gitignored) so `docker compose` and `python-dotenv` parse cleanly.
5. **Ruff Configuration Consistency (`backend/pyproject.toml`):** Set `src = ["backend", "."]` and `[tool.ruff.lint.isort] known-first-party = ["app", "tests"]` so `ruff check backend` and `ruff check backend --config backend/pyproject.toml` behave identically from any working directory without disabling `I001`.
6. **Live Verification Script Safety & Positive Ticket Mutation Coverage:** Hardened `verify_business_apis.py` to reject non-loopback or credential-bearing URLs before loading `.env`, disable HTTP redirects (`follow_redirects=False`), validate local DB host + `APP_ENV`, block any ticket `/replies` or `/resolve` requests in read-only mode (`_assert_read_only_request`), and fail if any expected check (`30`) is missing or skipped. Added `test_live_server_positive_ticket_mutations_on_disposable_db` to verify customer/agent/admin replies, agent/admin resolutions, `resolution_note` persistence, `403` customer-resolve denial, `409` duplicate/post-close rejections, and concurrent reply+resolve against an isolated Uvicorn server and disposable PostgreSQL DB.

---

## 7. Verification Summary & How to Rerun

- **Live API Script:** `30 / 30` strictly read-only checks passed against `http://127.0.0.1:8000` (`failed: 0`, `missing_checks: 0`, exit code `0`).
- **Automated Suite:** `70 / 70` `pytest` tests passed (including isolated live Uvicorn ticket mutations), `ruff check backend`, `ruff check backend --config backend/pyproject.toml`, `ruff format --check backend`, `pip check`, and `alembic check` all exited `0`.
- **Rerun Commands (Windows PowerShell):**
```powershell
# 1. Run full automated pytest suite + Ruff + pip + Alembic
.\.venv\Scripts\python.exe -m pytest backend\tests -v -c backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff check backend
.\.venv\Scripts\python.exe -m ruff check backend --config backend\pyproject.toml
.\.venv\Scripts\python.exe -m ruff format --check backend
.\.venv\Scripts\python.exe -m pip check
Push-Location backend; ..\.venv\Scripts\python.exe -m alembic check; Pop-Location

# 2. Run read-only live verification against running Uvicorn server
.\.venv\Scripts\python.exe backend\scripts\verify_business_apis.py --base-url http://127.0.0.1:8000
```

---

## 8. Remaining Limitations & Production Readiness Gaps

- **Implemented & Verified:** Auth, RBAC, PostgreSQL/pgvector, synthetic seeding, and 8 deterministic business endpoints.
- **Pending:** AI/LLM Gateway (Module 3), RAG pipeline (Module 4–5), LangGraph agentic chat (Module 6), Frontend (Module 8), Prometheus/Grafana (Module 10).
- **Not Yet Production Validated:** In-memory rate limiters are process-local (Redis needed for multi-worker scaling); public holidays are not modeled in `add_business_days()`; full-app Docker Compose and CI/CD remain pending.
