# SupportIQ — Security & Reliability Architecture

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Related Docs:** [PRD.md](./PRD.md) | [API_CONTRACTS.md](./API_CONTRACTS.md) | [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md)

---

## 1. Authentication, Authorization & RBAC

- **Mandatory Authentication:** All order, refund, chat, feedback, and ticket endpoints require a valid signed JWT (`Authorization: Bearer <token>`).
- **Password Security:** Passwords hashed using `bcrypt` or `argon2` (never stored in plaintext).
- **Role-Based Access Control (RBAC):**
  - `customer`: Can access only their own conversations, orders, refunds, and tickets.
  - `agent`: Can view, reply to, and resolve escalated tickets; cannot manage KB or run admin evals.
  - `admin`: Full access to KB management, eval runner, and ticket dashboard.

---

## 2. Customer Data Isolation

- Every repository query for `orders`, `refunds`, `conversations`, and `tickets` (when called by a `customer`) filters strictly by `user_id == current_user.id` at the SQLAlchemy query layer.
- Attempting to access another customer's `order_number` returns `404 Not Found` (or `403 Forbidden`) without leaking existence or record details to the LLM or response.

---

## 3. Secret Management & Input Validation

- **Secrets:** API keys (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL`) are loaded exclusively via `.env` / environment variables (excluded by `.gitignore`) and **never committed to Git**.
- **Input Validation:** Pydantic v2 validates all payloads (max message length 2,000 chars, strict UUIDs, `extra="forbid"`). SQLAlchemy parameterized queries prevent SQL injection.

---

## 4. PII Protection & Data Retention

- **Synthetic Data Only:** All customer records, orders, and emails are synthetic.
- **LLM Prompt Minimization:** Strip unnecessary PII (full address, phone, email) before sending context to external Gemini/OpenRouter APIs.
- **Retention *(Fictional Project Assumptions)*:**
  - Synthetic conversations & messages: **30 days** (purged via `expires_at` cleanup).
  - Synthetic audit logs & AI execution logs: **90 days**.

---

## 5. Prompt Injection Prevention & Tool Permission Boundaries

- **Defense-in-Depth:** Prompt injection risks **cannot be eliminated completely**, so SupportIQ enforces hard architectural boundaries:
  1. **Zero Privileged Tools:** The LLM has **no** tool to approve refunds, modify orders, execute raw SQL, or query other users.
  2. **Deterministic Output Validator:** Verifies `order_id`, monetary amounts, delivery dates, and refund status against DB truth before returning any AI reply.
  3. **Audit Logging:** All logins, denied access attempts, DB lookups, KB edits, and ticket actions are recorded in `audit_logs`.

---

## 6. Rate Limiting, Provider Outages & Safe Fallbacks

- **API Rate Limiting:** FastAPI middleware limits chat requests per user (e.g., 30 req/min) to protect free-tier LLM quotas.
- **Provider Outages & Fallback:**

### Diagram 7: LLM Provider Fallback

```mermaid
flowchart TD
    A["LLM Gateway Request"] --> B["Primary: Gemini Free API (8s timeout)"]
    B --> C{"200 OK?"}
    C -- "Yes" --> D["Deterministic Output Validator"]
    C -- "No (429 / 5xx / Timeout)" --> E["Fallback: OpenRouter :free (10s timeout)"]
    E --> F{"200 OK?"}
    F -- "Yes" --> D
    F -- "No" --> G["Safe Static Fallback Message + Auto-Escalate Ticket"]
    D -- "Valid" --> H["Return Verified Reply"]
    D -- "Invalid" --> G
```

### Diagram 8: Human Escalation Workflow

```mermaid
flowchart TD
    A["Escalation Trigger (Complaint / Damaged / Refund Auth / Validation Fail / Outage)"] --> B["Create Ticket in tickets Table with AI Summary"]
    B --> C["Agent Views Ticket in Dashboard"]
    C --> D["Agent Replies via POST /tickets/{id}/replies"]
    D --> E["Agent Resolves via PATCH /tickets/{id}/resolve"]
    E --> F["Log Action in audit_logs (90-day Retention)"]
```
