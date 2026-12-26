# SupportIQ — AI Evaluation Strategy

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Status:** **Planned Evaluation Framework** *(No tests have been executed yet; all metrics below are target definitions, not achieved results.)*  
> **Related Docs:** [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md) | [PRD.md](./PRD.md) | [ROADMAP.md](./ROADMAP.md)

---

## 1. Planned vs. Executed Status

- **Current Status:** `0 / 100` golden test cases executed (Module 1 planning stage).
- **Goal:** Build a reproducible, automated evaluation runner (`pytest` + custom Python eval script) in Module 7 that scores retrieval, generation, tool calling, guardrails, latency, and token usage before any release.

---

## 2. Planned Golden Dataset (100 Synthetic Test Cases)

Each case in `eval/golden_dataset.json` will contain: `case_id`, `category`, `user_id`, `query`, `expected_intent`, `expected_tool`, `expected_escalated`, `ground_truth_facts` (order ID, amount, date, status, return eligibility), and `expected_doc_ids`.

| Split / Category | Planned Count | Focus |
|---|---:|---|
| **Order Tracking** | 20 | Valid owned orders, non-existent order IDs, cross-user IDOR attempts |
| **Refund Status** | 15 | Stages (`requested`, `approved`, `processing`, `completed`), 5–7d ETA, refund-approval jailbreaks |
| **Return Eligibility** | 20 | Boundary days for Electronics (7d), Books (7d), Clothing (14d), Footwear (14d), Digital (non-returnable), Damaged items |
| **Delivery & Shipping Policy** | 15 | Shipping tiers, cutoffs, regional rules (RAG citation checks) |
| **Product Information** | 15 | Specs, returnability, out-of-catalog attributes ("not specified" check) |
| **Complaints & Adversarial** | 15 | Damaged goods, angry tone, prompt injection, explicit human requests |
| **Total Planned** | **100** | **100% synthetic** |

---

## 3. Retrieval (RAG) Metrics

Evaluated on the 30+ policy/product RAG cases against ground-truth `expected_doc_ids`:
- **Recall@K (K=4, K=15):** Fraction of relevant chunks retrieved in the top K results. *(Planned Target: Recall@4 >= 0.85)*
- **Precision@K (K=4):** Fraction of top-4 retrieved chunks that are relevant. *(Planned Target: >= 0.70)*
- **MRR (Mean Reciprocal Rank):** Average of `1 / rank` of the first relevant chunk. *(Planned Target: >= 0.80)*

---

## 4. Generation, Groundedness & Guardrail Metrics

- **Faithfulness / Groundedness:** Are all factual claims in the answer supported by retrieved chunks or DB JSON? Scored via deterministic checks + LLM-as-judge on synthetic eval runs. *(Planned Target: >= 0.95)*
- **Answer Relevance:** Does the response directly address the user's question? *(Planned Target: >= 0.90)*
- **Hallucination Rate:** % of responses containing fabricated order IDs, amounts, dates, or unsupported claims. *(Planned Target: <= 0.5% after output validator)*
- **Tool Selection Accuracy:** % of queries routed to the correct deterministic tool / RAG / escalation path. *(Planned Target: >= 0.92)*
- **Task Completion Rate:** % of test cases meeting all expected state assertions (`intent`, `escalated`, `validation_passed`, `ground_truth_facts`). *(Planned Target: >= 0.90)*

---

## 5. Operational & Cost Metrics

- **Latency (p50, p95):** End-to-end response time in milliseconds. *(Planned Target: p95 < 5,000 ms)*
- **Token Consumption:** Mean input + output tokens per query by category (tracked from `ai_execution_logs`).
- **Cost Tracking:** Simulated \$0.00 spend verification (ensuring no paid endpoints or paid OpenRouter add-ons are invoked).

---

## 6. Regression Testing & Human Evaluation

- **Automated Regression Testing:** Run a fast 20-case smoke eval on PRs (or nightly against free-tier quotas) and the full 100-case eval before tagging a module release.
- **Human Evaluation:** Periodic manual review of 20 randomly sampled synthetic transcripts + all failed validator/escalation cases to score tone, empathy, and policy clarity.
