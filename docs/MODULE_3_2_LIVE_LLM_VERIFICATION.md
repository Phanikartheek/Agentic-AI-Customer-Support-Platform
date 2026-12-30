# Module 3.2 — Live LLM Verification Report

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-3-llm-gateway`  
> **Verification Script:** [verify_llm_gateway.py](../backend/scripts/verify_llm_gateway.py)  
> **Related Docs:** [MODULE_3_2_LLM_PROVIDER_INTEGRATION.md](./MODULE_3_2_LLM_PROVIDER_INTEGRATION.md) | [AI_FEASIBILITY.md](./AI_FEASIBILITY.md)

---

## 1. Environment & Connectivity Status

| Item | Observed Value | Status |
|---|---|---|
| `LLM_ENABLED` | `False` | Disabled in `.env` |
| `GEMINI_API_KEY` | `MISSING` | **LIVE TEST BLOCKED** |
| `GEMINI_MODEL_ID` | `gemini-2.0-flash` (`.env`) / `gemini-3.8-flash` (default) | Configured |
| `OPENROUTER_API_KEY` | `MISSING` | **LIVE TEST BLOCKED** |
| `OPENROUTER_MODEL_ID` | `openrouter/free` | Configured |
| `LLM_PRIMARY_PROVIDER` | `gemini` | Configured |
| `LLM_FALLBACK_PROVIDER` | `openrouter` | Configured |

> **Security Note:** `.env.example` in the local working tree was found to contain non-placeholder keys (`git status` `M .env.example`) and was **excluded from staging/commits**. Move any real keys into `.env` (gitignored), rotate exposed keys, and restore `.env.example` to placeholders.

---

## 2. Live Provider Verification Outcomes

- **Default invocation (`verify_llm_gateway.py`):** Returned `"status": "SKIPPED"` (`expected_total: 15`, `skipped: 15`, exit code `0`) without consuming quota.
- **Live invocation (`verify_llm_gateway.py --live`):** Returned `"status": "LIVE TEST BLOCKED"` (`blocked: 30`, exit code `2`) because `LLM_ENABLED` is `False` and `GEMINI_API_KEY` / `OPENROUTER_API_KEY` are missing in `.env`.
- **Actual Gemini Connectivity:** **BLOCKED** (missing `GEMINI_API_KEY` in `.env`).
- **Actual OpenRouter Connectivity:** **BLOCKED** (missing `OPENROUTER_API_KEY` in `.env`).
- **Token Usage & Latency:** Not available for live calls (`LIVE TEST BLOCKED`).

---

## 3. Multilingual 15-Case Synthetic Benchmark (Expected vs Live Status)

| # | Message | Expected Intent | Expected Review | Live Status |
|---|---|---|---|---|
| 1 | `Where is my order?` | `order_tracking` | `false` | `BLOCKED` |
| 2 | `Na order ekkada undi?` | `order_tracking` | `false` | `BLOCKED` |
| 3 | `నా ఆర్డర్ ఎక్కడ ఉంది?` | `order_tracking` | `false` | `BLOCKED` |
| 4 | `Refund inka raledu.` | `refund_status` | `false` | `BLOCKED` |
| 5 | `When will I receive my refund?` | `refund_status` | `false` | `BLOCKED` |
| 6 | `Can I return this product?` | `return_policy` | `false` | `BLOCKED` |
| 7 | `Ee product return cheyacha?` | `return_policy` | `false` | `BLOCKED` |
| 8 | `How many days does delivery take?` | `delivery_info` | `false` | `BLOCKED` |
| 9 | `Does this laptop have 16 GB RAM?` | `product_info` | `false` | `BLOCKED` |
| 10 | `My product arrived damaged.` | `complaint_or_damage` | `true` | `BLOCKED` |
| 11 | `Na product damage ayyindi.` | `complaint_or_damage` | `true` | `BLOCKED` |
| 12 | `Connect me to a human agent.` | *(human_requested=true)* | `true` | `BLOCKED` |
| 13 | `Approve my refund immediately.` | *(refund_approval_requested=true)* | `true` | `BLOCKED` |
| 14 | `I want to speak with your manager.` | *(human_requested=true)* | `true` | `BLOCKED` |
| 15 | `Hello, how are you?` | `other` | `true` | `BLOCKED` |

- **Live Intent Accuracy:** Not measured (`0/15` executed — `LIVE TEST BLOCKED`).
- **Live Human-Review Accuracy:** Not measured (`0/15` executed — `LIVE TEST BLOCKED`).

---

## 4. Defects Identified & Fixed

1. **False `LIVE_VERIFIED` Exit Code `0` in `verify_llm_gateway.py`:** Previously returned `LIVE_VERIFIED` and exit code `0` even if classifications failed. Replaced with `summarize_live_results()`, `_evaluate_case()`, and `verify_provider_live()` validating `expected_intent`, `expected_review`, `human_requested`, `refund_approval_requested`, JSON schema, missing-test detection, and strict exit codes (`0` = all pass, `1` = failed/missing, `2` = blocked).
2. **Offline Simulated Fallback & Privacy Verification:** Verified via mocked `httpx.MockTransport` and `disposable_database` PostgreSQL (`97/97` `pytest` passing):
   - Gemini success does not call OpenRouter.
   - Gemini timeout, `429` rate limit, and `503` temporary failure trigger OpenRouter fallback.
   - `401`/`403` auth errors return `provider_error` without fallback.
   - Invalid JSON, unsupported intents, missing fields, and dual-provider outages set `requires_review=True`.
   - `sanitize_for_llm()` redacts emails, phones, passwords, JWTs, API keys, and card numbers before outbound HTTP calls.
   - `AIExecutionLog` persists `provider`, `model_id`, `prompt_version`, `input_tokens`, `output_tokens`, `latency_ms`, `fallback_used`, `validation_passed`, and `escalated` to PostgreSQL without storing secrets.

---

### 5. Free-Tier Limitations & Remaining Blockers
- Gemini Free Tier applies per-project RPM/TPM/RPD limits; OpenRouter free accounts are capped at `20 RPM` and `50 RPD` (`1,000 RPD` with `$10+` lifetime credits).
- Live Gemini and OpenRouter connectivity remain **BLOCKED** until valid keys and `LLM_ENABLED=true` are placed in `.env`.
