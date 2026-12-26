# SupportIQ — AI Architecture

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Related Docs:** [HLD.md](./HLD.md) | [LLD.md](./LLD.md) | [AI_EVALUATION.md](./AI_EVALUATION.md) | [SECURITY.md](./SECURITY.md)

---

## 1. Design Philosophy: When to Use AI vs. When NOT to Use It

Every AI component in SupportIQ has a clear boundary. If a task can be solved accurately with deterministic Python/SQL, **do not use an LLM**.

---

## 2. LLM Gateway, Provider Selection & Prompt Management

| Component | Why It Is Required | When NOT to Use It |
|---|---|---|
| **LLM Gateway** | Abstracts Gemini Free API and OpenRouter `:free` behind one async interface with timeouts, token logging, and automatic `429`/`5xx` failover. | Never bypass the gateway with direct SDK calls in business routes. |
| **Gemini Integration (Primary)** | Provides low-latency free-tier inference (`gemini-2.0-flash` / `gemini-2.5-flash`) for NLU and grounded drafting. | Do not use for 10,000/day production traffic on free tier, or for deterministic math/auth. |
| **OpenRouter Fallback** | Prevents total outage when Gemini hits `429 RESOURCE_EXHAUSTED` (configured via `OPENROUTER_FALLBACK_MODEL`). | Do not use paid add-ons (web search, moderation plugins) or rely on uncredited 50 RPD cap as primary. |
| **Configurable Model IDs** | Free-tier model snapshots deprecate frequently; env vars (`GEMINI_MODEL_ID`, `OPENROUTER_MODEL_ID`) allow zero-code swaps. | Do not hardcode model strings inside LangGraph nodes. |
| **Prompt Engineering & System Prompts** | Enforces ShopEase persona, strict "answer only from provided context" rules, and refusal of refund approvals. | Do not rely on system prompts alone for security/RBAC or output factuality. |
| **Prompt Versioning** | Tags every prompt (`classifier_v1.0`, `synthesizer_v1.0`) and logs it to `ai_execution_logs` for regression comparison. | Do not edit prompts silently without bumping version IDs. |
| **Token & Context Window Management** | Caps conversation history (e.g., last 6 turns) and retrieved chunks (top 4) to stay within free-tier TPM limits and latency budget. | Do not stuff entire order tables or full policy PDFs into prompts. |
| **Structured Outputs** | Forces Pydantic-validated JSON for intent classification and escalation summaries so downstream routing is deterministic. | Do not use free-form prose when code needs to branch on `intent` or `risk_flag`. |

---

## 3. RAG Pipeline: Ingestion, Hybrid Search, Reranking & Citations

### Diagram 5: RAG Pipeline

```mermaid
flowchart LR
    subgraph Offline["Document Ingestion"]
        D1["Upload Policy / Catalog Doc"] --> D2["Clean and Chunk (400-500 tokens, 50 overlap)"]
        D2 --> D3["Generate tsvector (PostgreSQL)"]
        D2 --> D4["Generate Embeddings (gemini-embedding-001)"]
        D3 --> DB[("PostgreSQL + pgvector")]
        D4 --> DB
    end
    subgraph Online["Query-Time Retrieval"]
        Q1["Customer Query"] --> Q2["Embed Query (or BM25 fallback)"]
        Q1 --> Q3["Full-Text Search (tsvector)"]
        Q2 --> Q4["Vector Search (pgvector cosine)"]
        Q3 --> Q5["Reciprocal Rank Fusion (Top 15)"]
        Q4 --> Q5
        Q5 --> Q6["CPU Cross-Encoder Reranker (Top 4)"]
        Q6 --> Q7["LLM Synthesis with Source Citations"]
    end
```

| Component | Why It Is Required | When NOT to Use It |
|---|---|---|
| **Document Ingestion & Chunking** | Splits long policies into focused ~400–500 token passages with metadata (`doc_type`, `title`, `section`). | Do not embed raw uncleaned HTML or entire 20-page PDFs as single chunks. |
| **Embedding Generation (`gemini-embedding-001`)** | Captures semantic similarity (*"send back my shoes"* <-> *"footwear return policy"*). | Do not re-embed unchanged documents on every startup; skip if query is purely an order ID lookup. |
| **Hybrid Search (Full-Text + `pgvector`)** | Combines exact keyword/SKU matching (`tsvector`) with semantic vector search (`pgvector`) via RRF. | Do not use vector-only search when exact SKUs or order codes matter. |
| **Cross-Encoder Reranking** | Re-scores top 15 hybrid candidates jointly with the query on CPU to boost Precision@4. | Do not run cross-encoder over the entire corpus (too slow on CPU) or on simple cached FAQs. |
| **Source Citations** | Attaches `[doc_title, chunk_id]` to policy/product answers for transparency and auditability. | Do not invent citations; only return chunk IDs actually retrieved. |

---

## 4. Controlled Agentic Workflow (LangGraph), Tool Calling & Memory

### Diagram 6: AI Agent Workflow (LangGraph)

```mermaid
stateDiagram-v2
    [*] --> PreCheck
    PreCheck --> Escalate: "Hard trigger (complaint/damaged/human req)"
    PreCheck --> CacheReply: "Static FAQ cache hit"
    PreCheck --> ClassifyIntent: "Needs NLU"
    ClassifyIntent --> Escalate: "High risk / refund approval / low confidence"
    ClassifyIntent --> DeterministicTools: "Order, Refund, or Return Check"
    ClassifyIntent --> HybridRAG: "Policy, Delivery, or Product Info"
    DeterministicTools --> SynthesizeReply
    HybridRAG --> SynthesizeReply
    SynthesizeReply --> OutputValidator
    OutputValidator --> Escalate: "Validation failed"
    OutputValidator --> DeliverReply: "Validation passed"
    CacheReply --> [*]
    DeliverReply --> [*]
    Escalate --> [*]
```

| Component | Why It Is Required | When NOT to Use It |
|---|---|---|
| **Intent Classification** | Routes queries into the 7 business categories and flags complaints/refund-approval attempts. | Do not use LLM classification when a deterministic button/command or exact FAQ cache matches. |
| **LangGraph Workflows** | Provides an explicit, inspectable state machine with deterministic conditional edges and bounded execution. | Do not build an unbounded ReAct loop that can call tools indefinitely. |
| **Tool Calling** | Lets the workflow invoke read-only, user-scoped Python functions (`get_order`, `get_refund`, `check_return_eligibility`). | **Never** expose refund-approval, DB-write, or cross-user SQL tools to the LLM. |
| **Conversation Memory** | Retains the last ~6 turns from PostgreSQL `messages` so follow-ups (*"What about the shoes in that order?"*) work. | Do not pass unlimited history (bloats tokens and leaks stale context). |

---

## 5. Human-in-the-Loop, Guardrails & Response Validation

| Component | Why It Is Required | When NOT to Use It |
|---|---|---|
| **Human-in-the-Loop (HITL)** | Required by business rules for complaints, damaged items, refund approvals, and unresolved queries. | Do not force human review for simple verified tracking or static FAQ answers. |
| **Guardrails (Input & Tool Boundaries)** | Blocks prompt injection attempts to trigger unauthorized actions and enforces mandatory auth before DB access. | Never treat prompt instructions as a substitute for backend RBAC. |
| **Hallucination Prevention & Deterministic Output Validation** | Grounding reduces hallucinations, and a deterministic Python validator verifies `order_id`, monetary amounts, delivery dates, and refund status against DB records before delivery. | Do not skip output validation on transactional replies; if validation fails, block and escalate. |
