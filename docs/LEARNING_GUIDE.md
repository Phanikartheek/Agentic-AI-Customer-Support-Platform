# SupportIQ — AI Engineering Learning Guide

> **Purpose:** Beginner-friendly, practical reference explaining every major concept used in SupportIQ—what it is, why we need it, and how to explain it in interviews.  
> **Related Docs:** [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md) | [ROADMAP.md](./ROADMAP.md) | [TECHNICAL_DECISIONS.md](./TECHNICAL_DECISIONS.md)

---

## 1. Modular Monolith & FastAPI
- **What is it?** One deployable backend application organized into clean internal folders (`auth`, `orders`, `rag`, `agent`, `tickets`).
- **Why is it required?** Gives clean separation of concerns without the network complexity and operational overhead of microservices.
- **What happens without it?** Either spaghetti code (everything in one file) or premature microservices that slow down a solo developer.
- **How does it work?** FastAPI routes HTTP requests to domain services via dependency injection (`Depends()`).
- **Where in SupportIQ?** `backend/app/`.
- **Alternatives:** Microservices, Django monolith.
- **How to test it?** `pytest` unit and API integration tests.
- **Interview answer:** *"We chose a FastAPI modular monolith so a single developer can move fast with clean domain boundaries and zero microservice network latency, while keeping each module easy to extract later if needed."*
- **Official Resource:** https://fastapi.tiangolo.com/

## 2. PostgreSQL + `pgvector`
- **What is it?** A relational database (`PostgreSQL`) with an extension (`pgvector`) that stores and searches AI vector embeddings.
- **Why is it required?** Keeps transactional order/refund data and semantic document vectors in one ACID-compliant database.
- **What happens without it?** You would need a separate vector database (more containers, sync bugs, or paid cloud services).
- **How does it work?** `document_chunks` stores text + `tsvector`; `embeddings` stores `VECTOR(768)` indexed with HNSW for fast cosine similarity.
- **Where in SupportIQ?** `db` container (`pgvector/pgvector:pg16`).
- **Alternatives:** FAISS (local file, no SQL), Pinecone (paid cloud).
- **How to test it?** Alembic migration + SQLAlchemy query tests.
- **Official Resource:** https://github.com/pgvector/pgvector

## 3. Prompt Engineering & Prompt Versioning
- **What is it?** Crafting clear system instructions and tagging them with version IDs (`synthesizer_v1.0`).
- **Why is it required?** Controls tone, enforces "answer only from context," and lets us track which prompt version caused a metric change.
- **What happens without it?** Inconsistent replies and silent regressions when someone tweaks prompt wording.
- **How does it work?** Prompts live in versioned files/registry and every call logs `prompt_version` to `ai_execution_logs`.
- **Where in SupportIQ?** `backend/app/ai/prompts/`.
- **How to test it?** Run the 100-case golden evaluation before and after any prompt change.
- **Official Resource:** https://ai.google.dev/gemini-api/docs/prompting-intro

## 4. Structured Outputs
- **What is it?** Forcing the LLM to return JSON matching a strict Pydantic schema (e.g., `{intent, risk_flag, order_number}`).
- **Why is it required?** Python code needs reliable fields to route workflows—free-form text breaks `if/else` routing.
- **What happens without it?** Fragile regex parsing over unpredictable LLM prose.
- **Where in SupportIQ?** Intent & risk classification and escalation summary generation.
- **How to test it?** Pydantic validation tests on LLM responses.

## 5. RAG, Hybrid Search & Cross-Encoder Reranking
- **What is it?** **RAG** fetches verified policy/product text at query time. **Hybrid search** combines keyword search (`tsvector`) + semantic vector search (`pgvector`). **Reranking** uses a cross-encoder model to score `(query, chunk)` pairs together for higher accuracy.
- **Why is it required?** Vector search alone misses exact SKUs; keyword search alone misses synonyms; reranking pushes the best evidence into the top 4 chunks.
- **What happens without it?** Missed policy clauses, lower Precision@4, and more hallucinated answers.
- **Where in SupportIQ?** Return Policy, Delivery Info, and Product Info queries.
- **How to test it?** Measure `Recall@K`, `Precision@K`, and `MRR` on the golden dataset.

## 6. LangGraph (Controlled Agentic Workflows)
- **What is it?** A Python library for building stateful, graph-based AI workflows with explicit nodes and conditional edges.
- **Why is it required?** Gives us bounded, inspectable routing (PreCheck -> Classify -> Tools/RAG -> Synthesize -> Validate -> Escalate).
- **What happens without it?** Unpredictable autonomous agent loops or tangled nested `if/else` spaghetti.
- **Alternatives:** Custom Python state machine, CrewAI/AutoGen.
- **How to test it?** Graph state-transition tests verifying every edge (e.g., damaged item -> `Escalate`).
- **Official Resource:** https://langchain-ai.github.io/langgraph/

## 7. Deterministic Guardrails & Output Validation
- **What is it?** Pure Python code that checks the LLM's final text against database truth (`order_id`, monetary amounts, delivery dates, refund status) before sending it to the user.
- **Why is it required?** Grounding alone reduces—but does not eliminate—hallucinations. Deterministic code catches numeric/ID mistakes before the customer sees them.
- **What happens without it?** An LLM could misstate a delivery date or invent an order number.
- **Where in SupportIQ?** `OutputValidator` right before response delivery.
- **How to test it?** Unit tests passing intentionally wrong dates/amounts/IDs to verify the validator blocks and escalates.

## 8. Prometheus & Grafana (Observability)
- **What is it?** Prometheus scrapes `/metrics` time-series counters/histograms from FastAPI; Grafana visualizes them as dashboards.
- **Why is it required?** You cannot improve latency, fallback rates, or token usage if you cannot see them.
- **What happens without it?** Flying blind when Gemini hits `429` or latency spikes.
- **Official Resource:** https://prometheus.io/docs/introduction/overview/
