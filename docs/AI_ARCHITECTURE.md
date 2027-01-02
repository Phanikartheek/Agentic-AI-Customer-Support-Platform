# SupportIQ — AI Agent & RAG Architecture

> **Project:** SupportIQ — Agentic AI Customer Support Platform
> **Related Docs:** [HLD.md](./HLD.md) | [LLD.md](./LLD.md) | [AI_EVALUATION.md](./AI_EVALUATION.md) | [SECURITY.md](./SECURITY.md)

---

## 1. Design Boundary: Deterministic Logic vs. AI

SupportIQ uses LLMs strictly for natural-language intent classification, grounded policy synthesis, and escalation summary drafting. Authentication, RBAC, order/refund/ticket lookups, return-window math (`policy.py`), and identifier validation (`validate_agent_reply`) are **100% deterministic**.

---

## 2. LLM Gateway (`backend/app/llm/`)

- **Primary Provider:** Google Gemini Free API (`gemini-3.1-flash-lite`, `4.0s` timeout).
- **Fallback Provider:** OpenRouter free models (`openrouter/free`, `6.0s` timeout, `max_tokens=256`, reasoning disabled). Paid OpenRouter models are rejected by Pydantic config validation (`validate_openrouter_free_model`).
- **Total Request Budget:** `10.0s` (`LLM_TOTAL_TIMEOUT_SECONDS`).
- **PII Sanitization (`sanitizer.py`):** Redacts emails, phone numbers, bearer tokens, and secrets before outbound provider calls.
- **Prompt Versioning & Telemetry:** Every LLM call is logged to `ai_execution_logs` (`support-intent-v2`, `support-rag-v1`, `support-escalation-v1`) with provider, model, latency, token counts, fallback flag, and validation status.

---

## 3. Controlled Agent Workflow (`backend/app/agent/`)

1. **Meaningless-Input Guard (`_is_meaningless_input`):** Empty, whitespace-only, or punctuation/symbol-only inputs (e.g., `"\\"`, `"???"`) return a polite prompt without invoking LLM, RAG, or ticket creation, while preserving valid short messages (`"hi"`, `"agent"`) and Unicode multilingual queries (e.g., Telugu).
2. **Entity Extraction (`entities.py`):** Extracts `ORD-*`, `REF-*`, `TKT-*`, and damage keywords from the current message with reverse-chronological conversation history fallback.
3. **Intent Classification:** `classify_customer_message` (`support-intent-v2`) classifies into `order_tracking`, `refund_status`, `ticket_status`, `return_policy`, `delivery_info`, `product_info`, `complaint_or_damage`, or `other`, with deterministic `_heuristic_intent` fallback when AI is disabled or unavailable.
4. **Routing & Stale-Context Guards:**
   - Human-agent requests, refund authorization requests, and damage/complaint queries escalate immediately.
   - `ticket_status` queries route to `tool_check_ticket`; stale/failed historical `TKT-*` references trigger a ticket-number clarification prompt rather than repeating not-found errors.
   - General policy questions (`"What is your return policy?"`) route to RAG even after an order or ticket was discussed; order-specific return checks route to `tool_check_return_eligibility`.
5. **Anti-Fabrication Output Validator (`validate_agent_reply`):** Blocks any `ORD-*`, `REF-*`, or `TKT-*` identifier in the assistant reply not present in DB/tool-verified allowlists.

---

## 4. Hybrid RAG Pipeline (`backend/app/rag/`)

1. **Ingestion (`ingest_document`):** Cleans text, computes SHA-256 content hash for deduplication, versions documents, splits into `300`-token chunks with `50`-token overlap, and stores PostgreSQL `tsvector` + `768`-dim `pgvector` embeddings (`gemini-embedding-001` or offline `DeterministicHashEmbeddingProvider`).
2. **Hybrid Retrieval & Reranking (`retrieve_chunks`, `rerank_candidates`):** Combines semantic cosine similarity (`0.70`), PostgreSQL FTS `ts_rank_cd` (`0.15`), and query-term lexical overlap (`0.15`) with stop-word and subject filtering (`rag_min_relevance_score=0.15`).
3. **Citation Precision (`format_citations`):** Filters citations to `>= 0.85 * top_score` and removes near-duplicate chunks (`_content_similarity >= 0.60`), preserving multiple citations only when genuinely distinct supporting sources are needed.
4. **Grounded Synthesis (`synthesize_grounded_answer`):** Frames retrieved excerpts as **untrusted reference data**, preserves exact policy figures, sets `supported=false` (escalating honestly) when evidence is insufficient, and falls back to extractive sentence selection if LLM providers are unavailable.

---

## 5. Prompt Injection Mitigations & Honest Limitations

- Prompt injection cannot be eliminated completely in external LLMs; SupportIQ mitigates risk via untrusted-data system framing, zero LLM authority to authorize refunds or access unowned records, owner-scoped SQLAlchemy queries, and deterministic `validate_agent_reply` checks.
- Structured escalation summaries (`support-escalation-v1` + `build_ai_summary` fallback) separate `Customer Issue (Claimed)` from `Verified References` and `Verified Findings`, and filter `verified_references` strictly against tool-verified IDs.
