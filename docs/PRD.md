# SupportIQ — Product Requirements Document (PRD)

> **Project:** SupportIQ — Agentic AI Customer Support Platform (Fictional Client: ShopEase)
> **Document Role:** Historical Module 1 Planning Blueprint (Implementation complete in `v1.0.0` / `v1.1.0`; see [README.md](../README.md) and [TESTING_AND_VERIFICATION.md](./TESTING_AND_VERIFICATION.md) for current implemented state)
> **Related Docs:** [BUSINESS_PROBLEM.md](./BUSINESS_PROBLEM.md) | [AI_FEASIBILITY.md](./AI_FEASIBILITY.md) | [HLD.md](./HLD.md) | [API_CONTRACTS.md](./API_CONTRACTS.md)

---

## 1. Product Vision

Build **SupportIQ**, a secure, observable, and guardrail-enforced AI customer support platform for ShopEase that resolves routine Tier-1 inquiries (order tracking, refund status, return policy, delivery info, product info) using grounded retrieval and deterministic backend rules, while seamlessly escalating complaints, damaged-item claims, and refund approvals to human support agents.

---

## 2. Business Objectives

| ID | Objective | Traceability |
|---|---|---|
| **BO-01** | Reduce repetitive manual Tier-1 support workload via grounded automation. | [BUSINESS_PROBLEM.md §6](./BUSINESS_PROBLEM.md) |
| **BO-02** | Improve response speed (< 5s target for AI-handled queries) and policy consistency. | [BUSINESS_PROBLEM.md §6](./BUSINESS_PROBLEM.md) |
| **BO-03** | Enforce strict data isolation, deterministic financial/eligibility math, and zero autonomous refunds. | [BUSINESS_PROBLEM.md §15](./BUSINESS_PROBLEM.md) |
| **BO-04** | Provide human agents with structured escalation summaries and view/reply/resolve workflows. | [BUSINESS_PROBLEM.md §17](./BUSINESS_PROBLEM.md) |
| **BO-05** | Operate the MVP demo (10 simulated concurrent users) at \$0 infrastructure cost using free-tier LLMs and local Docker Compose. | [AI_FEASIBILITY.md §5](./AI_FEASIBILITY.md) |

---

## 3. Stakeholders

- **ShopEase Customers:** End users seeking fast, accurate order, refund, policy, and product support.
- **Support Agents:** Human specialists reviewing, replying to, and resolving escalated tickets.
- **Knowledge / Support Admins:** Staff managing policy/catalog documents and reviewing AI evaluation & observability dashboards.
- **AI / Platform Engineer:** Solo developer building, evaluating, monitoring, and maintaining SupportIQ.

---

## 4. User Personas

1. **Maya (Customer):** Needs instant, accurate order tracking and return eligibility without waiting in a queue.
2. **David (Frustrated Customer):** Received a damaged item; needs immediate acknowledgement and smooth handoff to a human agent.
3. **Priya (Support Agent):** Needs a clean dashboard showing escalated tickets, AI summaries, and full transcripts so she can reply and resolve quickly.
4. **Marcus (Admin / Ops Lead):** Needs knowledge base upload/reindex controls, AI evaluation metrics, and Prometheus/Grafana health visibility.

---

## 5. User Stories

| Story ID | Persona | User Story | Priority |
|---|---|---|---|
| **US-01** | Customer | As a customer, I want to log in securely so that only I can view my orders and refunds. | Must |
| **US-02** | Customer | As a customer, I want to ask where my order is in natural language and get verified tracking details. | Must |
| **US-03** | Customer | As a customer, I want to check my refund status and know the 5–7 business day settlement window. | Must |
| **US-04** | Customer | As a customer, I want to check if my item is returnable based on its category and delivery date. | Must |
| **US-05** | Customer | As a customer, I want accurate answers about shipping, delivery, and product specifications with source citations. | Must |
| **US-06** | Customer | As a customer with a damaged product or complaint, I want to be escalated to a human agent immediately. | Must |
| **US-07** | Customer | As a customer, I want to view my past conversations and submit thumbs-up/down feedback on AI replies. | Should |
| **US-08** | Support Agent | As a support agent, I want to view escalated tickets with an AI summary, reply to the customer, and mark tickets resolved. | Must |
| **US-09** | Admin | As an admin, I want to upload/manage knowledge base documents and trigger re-indexing for RAG. | Should |
| **US-10** | Engineer/Admin | As an engineer, I want to run automated AI/RAG evaluations and view latency, fallback, and error metrics in Grafana. | Should |

---

## 6. Functional Requirements

| Req ID | Requirement | Rules & Details |
|---|---|---|
| **FR-01** | **Account Authentication** | Mandatory JWT/session login before accessing personal orders, refunds, or chat history. |
| **FR-02** | **Customer Data Isolation** | Backend enforces `order.user_id == current_user.id` and `refund.user_id == current_user.id`. |
| **FR-03** | **AI Conversational Chat** | Multi-turn chat endpoint backed by LangGraph workflow, conversation memory, and grounded tool calling. |
| **FR-04** | **Order Tracking** | Deterministic lookup of order status, carrier, tracking number, and delivery date from PostgreSQL. |
| **FR-05** | **Refund Status Tracking** | Deterministic lookup of refund status and 5–7 business day settlement timeline after approval. AI cannot approve refunds. |
| **FR-06** | **Return Eligibility Checker** | Deterministic rules: Default 14d; Electronics & Books 7d; Clothing & Footwear 14d; Digital non-returnable; category rules override default; damaged items require human review. |
| **FR-07** | **Policy & Product RAG** | Hybrid retrieval (BM25/full-text + `pgvector`) + cross-encoder reranking over policy and product documents with source citations. |
| **FR-08** | **Complaint & Escalation Management** | Automatic ticket creation and human escalation for complaints, damaged products, refund approval requests, validation failures, or explicit human requests. |
| **FR-09** | **Support Agent Dashboard** | Authenticated agent UI/API to list, view, reply to, and resolve escalated tickets. |
| **FR-10** | **Conversation History & Feedback** | Persist synthetic conversations (30-day retention) and capture user feedback (rating + optional comment). |
| **FR-11** | **Knowledge Base Management** | Admin endpoints/UI to upload, chunk, embed, and manage policy/product documents. |
| **FR-12** | **Audit & AI Execution Logging** | Persist audit logs (90-day retention) and AI execution logs (provider, model, tokens, latency, fallback, validation). |

---

## 7. Non-Functional Requirements

| Req ID | Category | Requirement |
|---|---|---|
| **NFR-01** | **Performance** | Target AI-handled response latency < 5 seconds (p95) under 10 simulated concurrent demo users. |
| **NFR-02** | **Reliability** | Automatic fallback from Gemini Free API to OpenRouter free model on `429` / `5xx` / timeout; graceful static fallback if both fail. |
| **NFR-03** | **Security** | Password hashing (bcrypt/argon2), JWT auth, RBAC (`customer`, `agent`, `admin`), input validation (Pydantic), zero secrets in Git. |
| **NFR-04** | **Maintainability** | Modular monolith in Python 3.11 + FastAPI with clean service boundaries and Alembic DB migrations. |
| **NFR-05** | **Portability** | Runs locally on Windows (PowerShell compatible) via Docker Compose without GPU, Ollama, or AWS. |
| **NFR-06** | **Observability** | Structured JSON logs + Prometheus metrics (`/metrics`) + Grafana dashboards. |

---

## 8. AI Requirements

| Req ID | Requirement |
|---|---|
| **AIR-01** | **LLM Gateway:** Configurable primary (`Gemini Free API`) and fallback (`OpenRouter :free`) model IDs via environment variables. |
| **AIR-02** | **Prompt Versioning:** Store versioned system prompts (e.g., `v1.0.0`) and log the prompt version with every AI execution. |
| **AIR-03** | **Structured Outputs:** Enforce Pydantic-validated JSON schemas for intent classification and escalation summaries. |
| **AIR-04** | **Controlled Agent Workflow:** Use LangGraph state machine with explicit deterministic nodes, tool-calling boundaries, and human-escalation edges. |
| **AIR-05** | **Deterministic Output Guardrails:** Validate `order_id`, monetary amounts, delivery dates, and refund status in AI responses against retrieved DB truth. |
| **AIR-06** | **Evaluation Framework:** Custom evaluation runner measuring Recall@K, Precision@K, MRR, faithfulness, groundedness, hallucination rate, tool accuracy, and latency on a 100-case synthetic golden dataset. |

---

## 9. Acceptance Criteria

- **AC-01:** Unauthenticated requests to order/refund/chat endpoints return `401 Unauthorized`.
- **AC-02:** Customer A querying Customer B's `order_id` receives `403`/`404` with zero data leaked.
- **AC-03:** Category return eligibility returns exact deterministic results (e.g., Electronics Day 8 -> ineligible; Clothing Day 10 -> eligible; Digital -> non-returnable; Damaged -> human escalation).
- **AC-04:** Asking AI to approve a refund never executes a refund and routes/explains human-only approval.
- **AC-05:** Output validator blocks and escalates any response containing an unverified `order_id`, amount, date, or refund status.
- **AC-06:** Simulated Gemini `429` automatically triggers OpenRouter fallback and logs `fallback_used=true`.
- **AC-07:** Human agent can view an escalated ticket, send a reply, and mark it `resolved`.

---

## 10. MVP Scope vs Future Scope & MoSCoW Prioritization

| Feature | MoSCoW | Phase |
|---|---|---|
| Auth, RBAC & Data Isolation (`FR-01`, `FR-02`) | **Must Have** | MVP (Module 2) |
| Order/Refund/Return Deterministic Services (`FR-04`–`FR-06`) | **Must Have** | MVP (Module 2) |
| Gemini + OpenRouter Gateway & Prompt Versioning (`AIR-01`–`AIR-03`) | **Must Have** | MVP (Module 3) |
| Hybrid RAG + Reranking + Citations (`FR-07`) | **Must Have** | MVP (Modules 4–5) |
| LangGraph Workflow, Escalation & Guardrails (`AIR-04`, `AIR-05`) | **Must Have** | MVP (Module 6) |
| React + TypeScript + Tailwind Customer & Agent UI (`FR-03`, `FR-09`) | **Must Have** | MVP (Module 8) |
| 100-Case AI Eval Suite & Pytest/Playwright (`AIR-06`) | **Should Have** | MVP (Module 7) |
| Docker Compose, GitHub Actions, Prometheus & Grafana (`NFR-05`, `NFR-06`) | **Should Have** | MVP (Modules 9–10) |
| Multi-language Support & Voice/WhatsApp Channels | **Won't Have** | Future Scope |
| Live Carrier/Payment Gateway Integrations & Paid Cloud Auto-Scaling | **Won't Have** | Future Scope |

---

## 11. Business KPIs *(Proposed Targets — Not Measured Results)*

- **Tier-1 Automation Rate (Target):** 50%–65% of eligible Tier-1 inquiries resolved without escalation *(separate from ~80% routine share)*.
- **AI First Response Time (Target):** < 5 seconds (p95) under 10-user demo load.
- **Output Validation Pass Rate (Target):** >= 99.5%.
- **Unauthorized Refund Rate (Target):** 0%.
- **Complaint / Damaged-Item Escalation Recall (Target):** >= 95%.

---

## 12. Definition of Done (DoD)

A module or feature is **Done** only when:
1. Code is cleanly implemented with type hints and Pydantic validation.
2. Unit/integration tests (`pytest`) and/or E2E tests (`playwright`) pass.
3. Security and deterministic guardrail checks pass.
4. No secrets are committed; `.env.example` and `PROGRESS.md` are updated.
5. Docker Compose builds and health checks pass cleanly.
