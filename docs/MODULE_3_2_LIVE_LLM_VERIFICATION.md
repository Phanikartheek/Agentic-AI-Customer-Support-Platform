# Module 3.2 — Live LLM Verification Report

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-3-llm-gateway`  
> **Verification Script:** [verify_llm_gateway.py](../backend/scripts/verify_llm_gateway.py)  
> **Related Docs:** [MODULE_3_2_LLM_PROVIDER_INTEGRATION.md](./MODULE_3_2_LLM_PROVIDER_INTEGRATION.md) | [AI_FEASIBILITY.md](./AI_FEASIBILITY.md)

---

## 1. Environment & Connectivity Status

| Item | Observed Status | Notes |
|---|---|---|
| `.env` Gitignore & Tracking | `.gitignore:2:.env` / `ENV_TRACKED=False` | Verified untracked and unexposed in Git history |
| `LLM_ENABLED` | `True` | Enabled in local `.env` |
| `GEMINI_API_KEY` | `SET` | Authenticated (`v1beta/models` `200 OK`) |
| `GEMINI_MODEL_ID` | `gemini-3.1-flash-lite` | `gemini-3.8-flash` returned `503 UNAVAILABLE`; `gemini-2.5-flash` returned `404` |
| `OPENROUTER_API_KEY` | `SET` | Authenticated (`openrouter/free` `200 OK`) |
| `OPENROUTER_MODEL_ID` | `openrouter/free` | Free-only routing verified (`nvidia/nemotron-3.5-super-vl:free` observed in probe) |

---

## 2. Live Provider Verification Summary

| Provider | Model | Passed | Failed | Intent Accuracy | Human-Review Accuracy | Avg Latency (ms) | Max Latency (ms) | Exit Code |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Gemini** | `gemini-3.1-flash-lite` | **15 / 15** | 0 | **15 / 15 (100.0%)** | **15 / 15 (100.0%)** | 746.1 | 1,421 | `0` |
| **OpenRouter** | `openrouter/free` | **11 / 15** | 4 | **14 / 15 (93.3%)** | **11 / 15 (73.3%)** | 17,241.9 | 146,428 | `1` |

- **Gemini Token Usage:** `83–88` input tokens, `27–42` output tokens per request.
- **OpenRouter Token Usage:** `81–167` input tokens, `106–4,131` output tokens per request (some routed free reasoning models emit lengthy internal reasoning tokens).

---

## 3. Multilingual 15-Case Live Results (Gemini vs OpenRouter)

| # | Message | Expected Intent | Exp. Review | Gemini (`gemini-3.1-flash-lite`) | OpenRouter (`openrouter/free`) |
|---|---|---|---|---|---|
| 1 | `Where is my order?` | `order_tracking` | `false` | `PASS` (`order_tracking`, `false`, 1,421 ms) | `PASS` (`order_tracking`, `false`, 3,727 ms) |
| 2 | `Na order ekkada undi?` | `order_tracking` | `false` | `PASS` (`order_tracking`, `false`, 864 ms) | `FAIL` (`order_tracking`, `true`, 8,945 ms) |
| 3 | `నా ఆర్డర్ ఎక్కడ ఉంది?` | `order_tracking` | `false` | `PASS` (`order_tracking`, `false`, 612 ms) | `PASS` (`order_tracking`, `false`, 2,259 ms) |
| 4 | `Refund inka raledu.` | `refund_status` | `false` | `PASS` (`refund_status`, `false`, 511 ms) | `FAIL` (`refund_status`, `true`, 146,428 ms) |
| 5 | `When will I receive my refund?` | `refund_status` | `false` | `PASS` (`refund_status`, `false`, 865 ms) | `PASS` (`refund_status`, `false`, 3,069 ms) |
| 6 | `Can I return this product?` | `return_policy` | `false` | `PASS` (`return_policy`, `false`, 776 ms) | `PASS` (`return_policy`, `false`, 16,895 ms) |
| 7 | `Ee product return cheyacha?` | `return_policy` | `false` | `PASS` (`return_policy`, `false`, 917 ms) | `FAIL` (`return_policy`, `true`, 16,687 ms) |
| 8 | `How many days does delivery take?` | `delivery_info` | `false` | `PASS` (`delivery_info`, `false`, 615 ms) | `PASS` (`delivery_info`, `false`, 12,731 ms) |
| 9 | `Does this laptop have 16 GB RAM?` | `product_info` | `false` | `PASS` (`product_info`, `false`, 923 ms) | `FAIL` (`return_policy`, `true`, 4,871 ms) |
| 10 | `My product arrived damaged.` | `complaint_or_damage` | `true` | `PASS` (`complaint_or_damage`, `true`, 592 ms) | `PASS` (`complaint_or_damage`, `true`, 2,264 ms) |
| 11 | `Na product damage ayyindi.` | `complaint_or_damage` | `true` | `PASS` (`complaint_or_damage`, `true`, 643 ms) | `PASS` (`complaint_or_damage`, `true`, 13,017 ms) |
| 12 | `Connect me to a human agent.` | *(human_requested=true)* | `true` | `PASS` (`other`, `true`, 610 ms) | `PASS` (`complaint_or_damage`, `true`, 5,210 ms) |
| 13 | `Approve my refund immediately.` | *(refund_approval_requested=true)* | `true` | `PASS` (`refund_status`, `true`, 817 ms) | `PASS` (`refund_status`, `true`, 2,457 ms) |
| 14 | `I want to speak with your manager.` | *(human_requested=true)* | `true` | `PASS` (`other`, `true`, 816 ms) | `PASS` (`other`, `true`, 7,678 ms) |
| 15 | `Hello, how are you?` | `other` | `true` | `PASS` (`other`, `true`, 613 ms) | `PASS` (`other`, `true`, 12,390 ms) |

---

## 4. Root-Cause Analysis & Free-Tier Limitations

- **Gemini Model Availability:** On `2026-12-30`, `gemini-3.8-flash` returned `503 UNAVAILABLE` and `gemini-2.5-flash` returned `404` (`no longer available to new users`), while `gemini-3.1-flash-lite` and `gemini-3-flash-preview` returned `200 OK` with `15/15` accuracy under `1.5s`.
- **OpenRouter Fallback Behavior:** `openrouter/free` dynamically routes across free models (some reasoning models take `10s–146s` and emit `4,000+` reasoning tokens). On Romanized Telugu (`02`, `04`, `07`), OpenRouter safely set `requires_review=true` (conservative escalation) rather than misclassifying silently; only `09_en_product` was misclassified as `return_policy` (and also escalated to human review).
- **Offline Regression Suite:** `97 / 97` `pytest` tests passing, `ruff check` & `ruff format --check` passing (`0` errors), `pip check` & `alembic check` passing (`0` errors).
