# SupportIQ — High-Level System Design (HLD)

> **Project:** SupportIQ — Agentic AI Customer Support Platform
> **Architecture Style:** Modular Monolith (FastAPI + Python 3.13 + PostgreSQL 16/`pgvector` + React 19)
> **Related Docs:** [PRD.md](./PRD.md) | [LLD.md](./LLD.md) | [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md) | [DEVOPS_PLAN.md](./DEVOPS_PLAN.md)

---

## 1. System Architecture Overview

SupportIQ is implemented as a **single-repo modular monolith** orchestrated via **Docker Compose** (`compose.full.yaml`). Keeping all backend domains (Authentication/RBAC, Commerce/Tickets, Hybrid RAG, Controlled Agent Workflow, LLM Gateway, and Admin Analytics) in one FastAPI process eliminates microservice network overhead while maintaining clean module boundaries and deterministic database transactions.

```mermaid
flowchart TB
    subgraph Client["Frontend (React 19 + TypeScript + Tailwind CSS v4)"]
        UI_Cust["Customer Portal (/customer)\nAI Chat, Orders, Refunds, Tickets"]
        UI_Agent["Agent Workspace (/agent)\nQueue, Structured Summary, Reply/Resolve"]
        UI_Admin["Admin Console (/admin)\nAnalytics, KB Ingestion, Users, AI Logs"]
    end

    subgraph Backend["FastAPI Modular Monolith (Python 3.13)"]
        API["REST API (/api/v1/*) + Request ID & Logging Middleware"]
        AuthMod["Auth & RBAC (Argon2id, HS256 JWT, Permissions)"]
        BizMod["Deterministic Business Logic (Orders, Refunds, Return Policy)"]
        RAGMod["Hybrid RAG (pgvector + tsvector + CPU Reranker)"]
        AgentMod["Controlled Agent Workflow + Guardrails + Validator"]
        TicketMod["Ticket & Escalation Service (pg_advisory_xact_lock)"]
        LLMGateway["LLM Gateway (Gemini Free -> OpenRouter :free)"]
        Metrics["Authenticated /metrics (Bearer Scrape Token / Admin JWT)"]
    end

    subgraph Data["Data Layer (Docker)"]
        PG[("PostgreSQL 16 + pgvector\n16 Tables + Composite Ownership")]
    end

    subgraph External["External Free-Tier LLM APIs"]
        Gemini["Google Gemini Free API + Embeddings"]
        OpenRouter["OpenRouter :free Models"]
    end

    subgraph Observability["Monitoring Stack (Docker, 127.0.0.1)"]
        Prom["Prometheus"]
        Graf["Grafana"]
    end

    Client -->|"HTTPS / REST JSON"| API
    API --> AuthMod & BizMod & RAGMod & AgentMod & TicketMod
    AuthMod & BizMod & RAGMod & TicketMod --> PG
    AgentMod --> BizMod & RAGMod & LLMGateway
    LLMGateway --> Gemini
    LLMGateway -.->|"Timeout / 429 / 5xx Fallback"| OpenRouter
    Prom -->|"Bearer Token Scrape"| Metrics
    Graf --> Prom
```

---

## 2. System Components & Responsibilities

| Component | Technology | Responsibility |
|---|---|---|
| **Frontend** | React 19, TypeScript, Vite, Nginx | Role-gated SPAs with outage-safe `AuthContext`, client-side form guards, and Nginx reverse proxy (`/api/`, `/health`). |
| **API & Middleware** | FastAPI, Pydantic v2, Uvicorn | Input validation, `X-Request-ID` correlation, redacted JSON logging, in-memory sliding-window rate limiting, safe error envelopes. |
| **Business Core** | SQLAlchemy 2.x Async, `policy.py` | Owner-scoped order/refund lookups, status-first return eligibility, 5–7 business-day settlement ETA, row-locked ticket mutations. |
| **AI & RAG Layer** | `agent/`, `rag/`, `llm/` | Bounded intent classification (`support-intent-v2`), `ORD-*`/`REF-*`/`TKT-*` extraction, hybrid search, grounded synthesis (`support-rag-v1`), anti-fabrication output validation. |
| **Database** | PostgreSQL 16 + `pgvector` | 16 normalized tables, composite ownership FKs, feedback integrity trigger, `tsvector` GIN + `pgvector` cosine search. |
| **Monitoring** | Prometheus + Grafana | Scrapes authenticated `/metrics` every 15s; Grafana visualizes request counts, latencies, and service health. |

---

## 3. End-to-End Chat & Escalation Data Flow

```mermaid
sequenceDiagram
    actor C as Customer
    participant FE as React UI
    participant API as FastAPI (/conversations/{id}/messages)
    participant RL as Chat Rate Limiter (20/min)
    participant AG as Controlled Agent
    participant DB as PostgreSQL
    participant LLM as Gemini / OpenRouter

    C->>FE: Send message
    FE->>API: POST message (Bearer JWT)
    API->>DB: Verify conversation ownership (user_id)
    API->>RL: Check per-user limit (429 if exceeded)
    API->>DB: Persist customer Message
    API->>AG: run_support_agent(message, history)
    AG->>AG: Meaningless-input guard & entity extraction
    AG->>LLM: Classify intent (4s/6s/10s timeout)
    alt Transactional (Order / Refund / Ticket / Return)
        AG->>DB: Owner-scoped deterministic tool query
    else Policy / FAQ
        AG->>DB: Hybrid pgvector + FTS search
        AG->>LLM: Synthesize grounded answer (support-rag-v1)
    end
    AG->>AG: validate_agent_reply (block unverified IDs)
    opt Escalation Needed
        AG->>DB: pg_advisory_xact_lock + create_or_get_escalation_ticket
    end
    API-->>FE: ChatTurnResponse (reply, citations, escalated, ticket_number)
```

---

## 4. Key Architecture Decisions & Trade-Offs

- **Modular Monolith vs. Microservices:** Chosen to avoid distributed tracing/network overhead for a single-team portfolio platform; internal packages (`agent/`, `rag/`, `llm/`, `services/`) remain cleanly separable.
- **Controlled Python State Machine vs. Heavy Agent Framework:** Using a bounded deterministic workflow in `backend/app/agent/workflow.py` (`_MAX_STEPS`) keeps routing, tool permissions, and output validation transparent and testable without framework lock-in.
- **In-Memory Rate Limiting vs. Redis:** Zero extra infrastructure for single-worker local Docker deployment; documented trade-off is per-process state that requires Redis for multi-worker horizontal scaling.
- **Free-Tier LLM Gateway:** Dual-provider adapter (`gemini-3.1-flash-lite` primary + `openrouter/free` fallback) minimizes outage impact at zero cost, while deterministic fallbacks keep core business APIs operational when AI providers are unavailable.
