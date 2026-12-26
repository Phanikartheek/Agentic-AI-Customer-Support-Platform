# SupportIQ — High-Level System Design (HLD)

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Architecture Style:** Modular Monolith (FastAPI + LangGraph + PostgreSQL/pgvector + React)  
> **Related Docs:** [PRD.md](./PRD.md) | [LLD.md](./LLD.md) | [DATABASE_DESIGN.md](./DATABASE_DESIGN.md) | [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md) | [DEVOPS_PLAN.md](./DEVOPS_PLAN.md)

---

## 1. Complete System Architecture

SupportIQ is designed as a **single-repo modular monolith** orchestrated via **Docker Compose** for local Windows/Linux execution. Keeping all backend domains (Auth, Orders/Refunds, RAG, LangGraph Agent, Tickets, Admin/Eval) inside one FastAPI application avoids microservice network overhead while maintaining strict internal module boundaries.

### Diagram 1: Complete System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend (React + TypeScript + Tailwind CSS)"]
        UI_Chat["Customer Chat and History UI"]
        UI_Agent["Support Agent Ticket Dashboard"]
        UI_Admin["Admin KB and Eval Dashboard"]
    end

    subgraph Backend["FastAPI Modular Monolith (Python 3.11)"]
        API["REST API Layer (/api/v1/*) + Auth Middleware"]
        AuthMod["Auth and RBAC Module"]
        BizMod["Deterministic Business Module (Orders, Refunds, Returns)"]
        RAGMod["Hybrid RAG Module (BM25 + pgvector + Reranker)"]
        AgentMod["LangGraph Agentic Workflow + Guardrails"]
        TicketMod["Ticket and Escalation Module"]
        LLMGateway["LLM Gateway (Gemini Free -> OpenRouter Fallback)"]
        Metrics["Prometheus /metrics Exporter"]
    end

    subgraph Data["Data Layer (Docker)"]
        PG[("PostgreSQL 16 + pgvector")]
    end

    subgraph External["External Free-Tier LLM APIs"]
        Gemini["Google Gemini Free API + Embeddings"]
        OpenRouter["OpenRouter Free Models"]
    end

    subgraph Observability["Monitoring Stack (Docker)"]
        Prom["Prometheus"]
        Graf["Grafana Dashboards"]
    end

    UI_Chat --> API
    UI_Agent --> API
    UI_Admin --> API
    API --> AuthMod
    API --> BizMod
    API --> AgentMod
    API --> TicketMod
    AgentMod --> BizMod
    AgentMod --> RAGMod
    AgentMod --> TicketMod
    AgentMod --> LLMGateway
    LLMGateway --> Gemini
    LLMGateway -. "Fallback on 429/5xx" .-> OpenRouter
    RAGMod --> Gemini
    AuthMod --> PG
    BizMod --> PG
    RAGMod --> PG
    TicketMod --> PG
    Prom --> Metrics
    Graf --> Prom
```

---

## 2. Component Responsibilities

| Component | Responsibility |
|---|---|
| **React Frontend** | Customer login/chat/orders/feedback UI; Agent escalation queue (view/reply/resolve); Admin KB upload & metrics links. |
| **FastAPI API Layer** | Request validation (Pydantic), JWT authentication, rate limiting, CORS, and routing to internal modules. |
| **Auth & RBAC Module** | User registration/login, password hashing, JWT issuance, role enforcement (`customer`, `agent`, `admin`). |
| **Deterministic Business Module** | Order tracking lookup, refund status lookup, 5–7 day settlement rules, category-override return-window eligibility engine. |
| **Hybrid RAG Module** | Document chunking, `gemini-embedding-001` vector generation, PostgreSQL full-text + `pgvector` hybrid search, CPU cross-encoder reranking. |
| **LangGraph Agent Module** | Controlled state machine for intent/risk routing, deterministic tool invocation, response synthesis, output validation, and escalation. |
| **LLM Gateway** | Unified async client with configurable model IDs, timeouts, retries, token/latency logging, and Gemini -> OpenRouter fallback. |
| **Ticket & Escalation Module** | Creates escalated tickets with AI summary + reason code; supports agent view, reply, and resolve workflows. |
| **Observability Stack** | `/metrics` endpoint scraped by Prometheus and visualized in Grafana (latency, error rates, fallback count, token usage). |

---

## 3. Frontend and Backend Communication

- **Protocol:** HTTPS/HTTP REST JSON over `/api/v1/*` with `Authorization: Bearer <jwt_token>`.
- **Validation:** Every request and response body is strictly typed using **Pydantic v2** schemas on the backend and **TypeScript** interfaces on the frontend.
- **Agent Replies:** For the 10-user demo, the frontend uses clean REST polling (e.g., every 3–5 seconds when a ticket is open/escalated) or optional Server-Sent Events (SSE) for low complexity.

---

## 4. AI Orchestration (LangGraph)

Rather than an unconstrained autonomous loop, SupportIQ uses a **bounded LangGraph `StateGraph`**:
1. `classify_intent`: Hybrid rules + structured LLM JSON output classifies intent and detects risk (complaint, damaged item, refund request, human request).
2. `route_action`: Conditional edge routes to:
   - `escalate_node` (if high-risk or explicit human request)
   - `deterministic_tool_node` (order/refund/return-window lookup with strict `user_id` ownership)
   - `rag_retrieval_node` (policy/product hybrid search + reranking)
3. `synthesize_response`: Calls LLM Gateway with retrieved context + prompt version.
4. `validate_output`: Deterministic validator checks `order_id`, monetary amounts, delivery dates, and refund status; on mismatch, routes to `escalate_node`.

---

## 5. Database Architecture

- **Single PostgreSQL 16 instance** with the **`pgvector`** extension enabled.
- Stores relational entities (`users`, `orders`, `refunds`, `tickets`, `conversations`, `audit_logs`, `ai_execution_logs`) alongside `document_chunks` and `embeddings` (`vector` column with HNSW/IVFFlat index) in one transactional database.
- Schema migrations managed exclusively by **Alembic**.

---

## 6. RAG Architecture

1. **Ingestion:** Admin uploads Markdown/PDF/text policy or product docs -> cleaned -> split into overlapping chunks (~400–500 tokens) -> embedded via `gemini-embedding-001` -> stored in PostgreSQL + `pgvector`.
2. **Retrieval:** Query executes **hybrid search** combining PostgreSQL `tsvector` (keyword/BM25-style) + `pgvector` cosine similarity via Reciprocal Rank Fusion (RRF).
3. **Reranking:** Top-K candidates (e.g., 15) are scored by a lightweight CPU **cross-encoder reranker** (e.g., `ms-marco-MiniLM-L-6-v2` via `sentence-transformers` or ONNX) to select the top 3–5 chunks with source citations.

---

## 7. Provider Fallback Architecture

- **Primary:** Google Gemini Free API (configurable model ID, e.g., `gemini-2.0-flash`).
- **Fallback:** OpenRouter free model (configurable model ID, e.g., `openrouter/free` or specific `:free` model).
- **Trigger Conditions:** HTTP `429` (rate limit), `5xx` server errors, or request timeout (> 8s).
- **Last Resort:** If both providers fail, return a safe deterministic message and auto-create an escalation ticket.

---

## 8. Monitoring Architecture

- FastAPI exposes `/metrics` via `prometheus-fastapi-instrumentator` plus custom AI counters/histograms (`supportiq_llm_requests_total`, `supportiq_llm_fallback_total`, `supportiq_llm_tokens_total`, `supportiq_guardrail_blocks_total`, `supportiq_escalations_total`).
- **Prometheus** scrapes `/metrics` every 15s; **Grafana** displays pre-configured dashboards for API health, LLM latency, token burn, fallback rate, and escalation rate.

---

## 9. Deployment Architecture

- **Local Development & Demo:** `docker-compose.yml` runs 5 containers:
  1. `db` (`pgvector/pgvector:pg16`)
  2. `backend` (FastAPI + Uvicorn)
  3. `frontend` (React + Vite / Nginx)
  4. `prometheus`
  5. `grafana`
- **CI/CD:** GitHub Actions runs linting, Pytest unit/integration tests, and Docker build verification on every PR to `main`.

---

## 10. Scalability Considerations

- **Current Demo Target (10 Simulated Users):** Single FastAPI worker + single PostgreSQL container + free-tier LLM APIs with FAQ caching.
- **Future Production Path (Beyond MVP):** Replacing free-tier keys with paid tier quotas, scaling FastAPI workers behind Nginx/load balancer, adding Redis for distributed FAQ/rate-limit caching, and enabling PostgreSQL read replicas—all without changing the modular monolith code boundaries.
