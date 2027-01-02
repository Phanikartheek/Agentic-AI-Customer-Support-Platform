# SupportIQ — Low-Level System Design (LLD)

> **Project:** SupportIQ — Agentic AI Customer Support Platform
> **Related Docs:** [HLD.md](./HLD.md) | [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [API_CONTRACTS.md](./API_CONTRACTS.md) | [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md)

---

## 1. Actual Repository Layout

```text
backend/app/
├── main.py                 # FastAPI app factory, CORS, middleware, rate limiters, /metrics
├── api/
│   ├── health.py           # Root /health and /health/ready
│   └── v1/
│       ├── router.py       # /api/v1 router aggregation
│       ├── health.py       # /api/v1/health and /api/v1/health/ready
│       ├── auth.py         # /register, /login, /me + get_current_user
│       ├── business.py     # /orders, /refunds, /tickets + row-locked replies/resolve
│       ├── conversations.py# /conversations, /messages (AI chat), /feedback
│       ├── knowledge.py    # /knowledge/documents, /reindex, /search
│       └── admin.py        # /admin/analytics, /users, /ai-logs
├── core/                   # config.py, security.py, permissions.py, rate_limit.py, metrics.py, logging.py, exceptions.py, middleware.py
├── db/                     # base.py, session.py (async engine + pool)
├── dependencies/           # authorization.py (require_roles, owner-scoped resource deps)
├── models/                 # audit.py, commerce.py, conversation.py, knowledge.py, user.py (16 tables)
├── schemas/                # auth.py, business.py, conversation.py, error.py, health.py, knowledge.py
├── services/               # auth_service.py, authorization_service.py, audit_service.py, escalation_service.py, policy.py
├── agent/                  # entities.py, tools.py, workflow.py
├── rag/                    # chunker.py, corpus.py, embeddings.py, service.py
├── llm/                    # gateway.py, sanitizer.py, service.py, providers/{gemini.py, openrouter.py}
└── seeding/                # config.py, runner.py, validators.py, users.py, products.py, orders.py, refunds.py, conversations.py, tickets.py, feedback.py

frontend/src/
├── App.tsx                 # Route definitions wrapped in AuthProvider
├── context/AuthContext.tsx # Explicit session states (initializing, authenticated, unauthenticated, unavailable)
├── components/
│   ├── AppShell.tsx        # Shared header + sign out
│   └── ProtectedRoute.tsx  # Role gate + outage-safe Retry Session / Sign Out UI
├── lib/
│   ├── api.ts              # Typed ApiError, 401 handler, network/5xx preservation
│   └── types.ts            # TypeScript API contracts
└── pages/
    ├── LoginPage.tsx, RegisterPage.tsx
    ├── CustomerDashboard.tsx
    ├── AgentDashboard.tsx
    └── AdminDashboard.tsx
```

---

## 2. Authentication & Outage-Safe Session Lifecycle

1. **Token Issuance (`auth_service.py`):** Passwords are hashed/verified via Argon2id off the event loop (`asyncio.to_thread`). Login issues HS256 JWTs containing `sub`, `exp`, `iat`, `role`, and `jti`.
2. **Backend Verification (`get_current_user`):** Every protected request decodes the JWT and reloads the `User` and `Role` from PostgreSQL, rejecting inactive users or revoked roles.
3. **Frontend Session Initialization (`AuthContext.tsx`):**
   - Cached `localStorage` user data is **never** trusted for authorization; `user` initializes to `null` and `status` starts as `"initializing"` when a token exists.
   - `GET /api/v1/auth/me` returning `401`/`403` clears `localStorage` and transitions to `"unauthenticated"` -> `/login`.
   - Network failures or `5xx` responses preserve `supportiq_token` and transition to `"unavailable"`, rendering a dedicated recovery screen with **Retry Session** (protected by `verifyingRef` against concurrent clicks and `authEpochRef` against stale responses after `logout()`).

---

## 3. AI Agent Workflow (`backend/app/agent/workflow.py`)

1. **Invalid-Input Guard:** `_is_meaningless_input(message)` rejects empty, whitespace-only, or punctuation/symbol-only inputs (requiring at least one Unicode alphanumeric character) before LLM/RAG/ticket calls, without arbitrary length minimums.
2. **Entity Extraction (`entities.py`):** Extracts `ORD-*`, `REF-*`, `TKT-*`, and damage keywords from the current message with reverse-chronological history fallback (`resolved_from_history`, `ticket_resolved_from_history`).
3. **Intent Classification (`llm/service.py`):** Calls `classify_customer_message` (`support-intent-v2`) or falls back to deterministic `_heuristic_intent`.
4. **Escalation & Tool Routing:**
   - Explicit human requests, refund approvals, and damage/complaint reports escalate immediately (`escalate=True`).
   - `ticket_status` routes to `tool_check_ticket`; stale/failed historical `TKT-*` IDs trigger a clarification prompt instead of repeating not-found errors.
   - `order_tracking`, `refund_status`, and order-specific `return_policy` route to owner-scoped deterministic tools (`tool_track_order`, `tool_check_refund`, `tool_check_return_eligibility` using `policy.return_check`).
   - General policy/product queries invoke `tool_search_knowledge` + `synthesize_grounded_answer` (`support-rag-v1`) with extractive fallback.
5. **Output Validation:** `validate_agent_reply` blocks any `ORD-*`, `REF-*`, or `TKT-*` identifier not present in tool-verified allowlists.

---

## 4. Ticket Lifecycle, Transactions & Concurrency

- **Duplicate Escalation Prevention (`escalation_service.py`):** `create_or_get_escalation_ticket` acquires `SELECT pg_advisory_xact_lock(hashtext(str(conversation.id)))` before checking for existing `open`/`in_progress` tickets, preventing both duplicate tickets and FK lock-upgrade deadlocks under concurrent requests.
- **Structured Escalation Summary:** Uses `synthesize_escalation_summary` (`support-escalation-v1`) when enabled, or deterministic `build_ai_summary` fallback, producing 6 clearly separated sections (`Customer Issue (Claimed)`, `Verified References`, `Verified Findings`, `Escalation Reason`, `Actions Taken`, `Recommended Next Action`).
- **Role-Separated Ticket Detail (`business.py`):** `GET /api/v1/tickets/{id}` returns `CustomerTicketDetailResponse` (omitting `ai_summary`) for customers and `TicketDetailResponse` (including `ai_summary`) for agents/admins.
- **Row-Locked Replies & Resolution (`append_message`):** Acquires `SELECT ... FOR UPDATE` on `Ticket`, rejecting replies to already-resolved tickets with `409 Conflict`. `AgentDashboard` pairs this with a synchronous `submittingRef` guard disabling both reply and resolve buttons while in flight.
