# SupportIQ — Technical Decisions & Trade-Offs

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Related Docs:** [HLD.md](./HLD.md) | [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md) | [DEVOPS_PLAN.md](./DEVOPS_PLAN.md)

---

## 1. Backend: FastAPI vs. Django vs. Express

| Criterion | FastAPI (Chosen) | Django | Express (Node.js) |
|---|---|---|---|
| **AI/Python Ecosystem** | Native Python 3.11 (LangGraph, Pydantic, cross-encoders) | Native Python, heavier ORM/admin | Requires Python sidecar for ML/LangGraph |
| **Async & Validation** | First-class `async/await` + Pydantic v2 | Async support improving, DRF heavier | Async native, manual validation (Zod/Joi) |
| **Trade-Off** | Less built-in admin UI than Django; ideal for API-first modular monolith. | | |

---

## 2. Database: PostgreSQL vs. MongoDB

- **Chosen:** **PostgreSQL 16**.
- **Why:** E-commerce orders, order items, refunds, RBAC, and audit logs are strongly relational and require ACID transactions. MongoDB lacks native `pgvector` + `tsvector` relational joins in one transactional store.

---

## 3. Vector Store: `pgvector` vs. FAISS vs. Pinecone

| Criterion | `pgvector` (Chosen) | FAISS | Pinecone |
|---|---|---|---|
| **Ops Complexity** | Zero extra service (lives inside PostgreSQL) | In-memory/local file; no SQL joins/ACID | External managed cloud service |
| **Cost & Constraints** | \$0 local Docker | \$0 local | Paid/cloud SaaS (violates constraints) |
| **Trade-Off** | Slightly slower than dedicated C++ FAISS at millions of vectors, but ideal for ShopEase's small-to-medium corpus. | | |

---

## 4. LLM Providers: Gemini Free API vs. OpenRouter Free

- **Chosen:** **Gemini Free API (Primary) + OpenRouter `:free` (Fallback)**.
- **Why:** Gemini Flash models provide fast prototyping throughput, while OpenRouter (`openrouter/free` or `:free` models) provides provider diversity when Gemini hits `429` limits—while staying \$0 with no Ollama.

---

## 5. Adaptation Strategy: RAG vs. Fine-Tuning

- **Chosen:** **Hybrid RAG + Prompt Engineering**.
- **Why:** Policies, shipping rules, and product catalogs change frequently. RAG updates immediately on document upload with source citations; fine-tuning cannot inject live order data and violates free-tier/simplicity constraints.

---

## 6. Orchestration: LangGraph vs. Custom Workflows

- **Chosen:** **LangGraph** (with deterministic Python nodes).
- **Why:** Provides explicit state management, conditional routing, and human-in-the-loop interruption points—teaching industry-standard agent orchestration without giving up deterministic guardrails.

---

## 7. Architecture Style: Modular Monolith vs. Microservices

- **Chosen:** **Modular Monolith**.
- **Why:** Implementable by a single developer, single Docker Compose service, zero inter-service network latency, and easy refactoring while keeping clean internal module boundaries.

---

## 8. Processing: Synchronous vs. Asynchronous

- **Chosen:** **Async FastAPI I/O (`async/await`)** for request handling + **background/async ingestion** for document indexing and evaluation runs.
- **Why:** Keeps chat interactive (< 5s target) while preventing blocking during external LLM HTTP calls.

---

## 9. Deployment: Local Docker vs. Cloud Deployment

- **Chosen:** **Local Docker Compose** (with CI/CD on GitHub Actions).
- **Why:** Strictly satisfies the "no AWS / no paid cloud infrastructure" constraint while teaching real containerization, Prometheus/Grafana monitoring, and reproducible builds.
