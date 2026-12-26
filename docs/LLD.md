# SupportIQ — Low-Level System Design (LLD)

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Related Docs:** [HLD.md](./HLD.md) | [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [API_CONTRACTS.md](./API_CONTRACTS.md) | [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md)

---

## 1. Module Responsibilities (Backend `app/` Layout)

```text
backend/app/
├── core/           # Config (Pydantic Settings), security (JWT/hashing), logging, exceptions
├── db/             # SQLAlchemy async engine, session dependency, Alembic base
├── models/         # SQLAlchemy ORM models (16 tables)
├── schemas/        # Pydantic v2 request/response DTOs
├── repositories/   # Data-access layer (scoped by user_id where applicable)
├── services/       # Deterministic business logic (orders, refunds, return_rules, tickets, audit)
├── ai/             # LLM gateway, prompt registry, RAG (chunker, embedder, hybrid, reranker), LangGraph, guardrails
├── api/v1/         # FastAPI routers (auth, chat, orders, refunds, tickets, kb, eval, health)
└── eval/           # Evaluation runner & RAG/AI metric calculators
```

---

## 2. Service Interfaces & Class Responsibilities

| Service / Class | Key Methods | Responsibility |
|---|---|---|
| `AuthService` | `register()`, `authenticate()`, `create_access_token()`, `get_current_user()` | Password hashing, JWT creation/verification, RBAC role checks. |
| `OrderService` | `get_user_orders(user_id)`, `get_order_by_id(user_id, order_id)` | Enforces ownership (`user_id`); raises `ResourceNotFoundError` if unowned/missing. |
| `RefundService` | `get_refund_status(user_id, refund_id)`, `get_settlement_eta(refund)` | Returns verified refund state + deterministic 5–7 business day ETA. |
| `ReturnEligibilityService` | `check_eligibility(order_item, is_damaged, request_date)` | Applies category overrides (Electronics/Books 7d, Clothing/Footwear 14d, Digital non-returnable, Default 14d) and flags damaged items for human review. |
| `TicketService` | `create_escalation(...)`, `list_tickets(...)`, `reply_ticket(...)`, `resolve_ticket(...)` | Manages human escalation queue (agent view, reply, resolve). |
| `LLMGateway` | `generate_text(...)`, `generate_structured(...)`, `embed_text(...)` | Calls Gemini Free API; falls back to OpenRouter `:free` on `429`/`5xx`/timeout; logs `ai_execution_logs`. |
| `HybridRetriever` | `search(query, top_k=15)` | Runs PostgreSQL `tsvector` + `pgvector` cosine search + RRF fusion. |
| `CrossEncoderReranker` | `rerank(query, chunks, top_n=4)` | Scores candidate chunks on CPU and returns top citations. |
| `OutputValidator` | `validate(response_text, grounded_facts)` | Deterministic regex/exact-match verification of `order_id`, monetary amounts, delivery dates, and refund status. |

---

## 3. Customer Request Lifecycle

### Diagram 2: Customer Request Lifecycle

```mermaid
sequenceDiagram
    actor C as Customer
    participant FE as React Frontend
    participant API as FastAPI + Auth
    participant LG as LangGraph Agent
    participant Biz as Deterministic Services/DB
    participant LLM as LLM Gateway (Gemini/OpenRouter)
    participant Val as Output Validator

    C->>FE: Sends support message
    FE->>API: POST /api/v1/chat/messages (Bearer JWT)
    API->>API: Verify JWT & extract user_id
    API->>LG: Invoke workflow(user_id, conversation_id, message)
    LG->>LLM: Classify intent & risk (structured JSON)
    alt High-Risk (Complaint / Damaged / Refund Approval)
        LG->>Biz: Create Escalation Ticket + Audit Log
        LG-->>API: Return escalation confirmation + ticket_id
    else Order / Refund / Return Check
        LG->>Biz: Fetch verified DB record (scoped to user_id) + Return Math
        LG->>LLM: Synthesize grounded reply
        LG->>Val: Validate IDs, amounts, dates, status
        alt Validation Fails
            LG->>Biz: Create Escalation Ticket
            LG-->>API: Safe fallback + escalation notice
        else Validation Passes
            LG-->>API: Verified AI reply + citations
        end
    end
    API-->>FE: 200 OK JSON response
    FE-->>C: Render reply
```

---

## 4. Dependency Injection

FastAPI `Depends()` injects:
- `get_db() -> AsyncSession` (per-request SQLAlchemy session with automatic rollback on exception).
- `get_current_user()` / `require_role(["agent", "admin"])` (enforces auth & RBAC before service execution).
- Singleton/app-state instances for `LLMGateway`, `CrossEncoderReranker`, and `PromptRegistry` so models/clients are not re-initialized per request.

---

## 5. Exception Handling & Validation

- **Input Validation:** Pydantic v2 schemas enforce string lengths, enum values, UUID/ID formats, and reject unexpected fields (`extra="forbid"`).
- **Custom Domain Exceptions:** `AuthenticationError` (401), `AuthorizationError` (403), `ResourceNotFoundError` (404), `RateLimitExceededError` (429), `LLMProviderUnavailableError` (503).
- **Global Exception Handler:** Maps domain exceptions to a uniform JSON error envelope (`{ "error": { "code", "message", "request_id" } }`) without leaking stack traces.

---

## 6. Authentication Workflow

### Diagram 3: Authentication Flow

```mermaid
flowchart TD
    A["User Submits Email + Password to /api/v1/auth/login"] --> B["Backend Queries users Table by Email"]
    B --> C{"User Exists and Password Hash Matches?"}
    C -- "No" --> D["Log Failed Attempt in audit_logs and Return 401"]
    C -- "Yes" --> E["Load User Role (customer, agent, admin)"]
    E --> F["Sign Short-Lived JWT Access Token (sub=user_id, role, exp)"]
    F --> G["Log Login Success in audit_logs and Return Token"]
    G --> H["Frontend Stores Token and Attaches Authorization: Bearer Header"]
    H --> I["Protected Endpoint Validates JWT Signature and Expiry"]
    I --> J{"Role Permitted and user_id Owns Resource?"}
    J -- "No" --> K["Return 403 Forbidden (or 404 for unowned order)"]
    J -- "Yes" --> L["Execute Service Logic"]
```

---

## 7. Agent State Management (LangGraph)

The LangGraph `AgentState` TypedDict/Pydantic model tracks per-turn state:
- `user_id`, `conversation_id`, `user_message`, `history` (last N turns)
- `intent`, `risk_flags`, `confidence`
- `grounded_facts` (dict of verified DB records & return eligibility)
- `retrieved_chunks` (list of cited RAG chunks)
- `draft_response`, `validation_passed`, `validation_errors`
- `escalated`, `ticket_id`, `provider_used`, `fallback_used`

---

## 8. Retry, Timeout, Idempotency & Failure Handling

- **Timeouts:** Gemini API timeout = `8.0s`; OpenRouter fallback timeout = `10.0s`.
- **Retries:** Maximum **1** short retry with jitter on transient network error before failing over to OpenRouter (prevents blowing the 5s latency budget).
- **Idempotency:** Chat message creation and ticket escalation accept an optional `Idempotency-Key` header (or client `message_uuid`) so accidental double-clicks do not create duplicate tickets or duplicate LLM calls.
- **Failure Handling:** If both LLM providers fail or `OutputValidator` rejects the response, the system never returns an unverified AI reply—it logs the failure, creates an escalation ticket, and returns a deterministic safe fallback message.
