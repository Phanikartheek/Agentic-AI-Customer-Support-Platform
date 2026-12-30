# Module 3.3 — LLM Gateway Reliability, Optimization & Final Verification

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-3-llm-gateway`  
> **Related Docs:** [MODULE_3_2_LLM_PROVIDER_INTEGRATION.md](./MODULE_3_2_LLM_PROVIDER_INTEGRATION.md) | [MODULE_3_2_LIVE_LLM_VERIFICATION.md](./MODULE_3_2_LIVE_LLM_VERIFICATION.md)

---

## 1. Key Improvements Implemented

1. **Configuration Consistency:** Aligned default `GEMINI_MODEL_ID` to `gemini-3.1-flash-lite` across `Settings`, `GeminiProvider`, `.env.example`, and tests.
2. **Strict Wall-Clock Timeout Management:**
   - Primary (`GEMINI_TIMEOUT_SECONDS`): `4.0s`
   - Fallback (`OPENROUTER_TIMEOUT_SECONDS`): `6.0s`
   - Overall request budget (`LLM_TOTAL_TIMEOUT_SECONDS`): `10.0s`
   - Enforced in `gateway.classify()` (`deadline = loop.time() + total_timeout`) and `verify_provider_live()` (`asyncio.timeout(...)`). `asyncio.CancelledError` propagates immediately.
3. **OpenRouter Free-Tier Optimization:**
   - Added `OPENROUTER_MAX_TOKENS=256` and `OPENROUTER_DISABLE_REASONING=true` (`reasoning: {"effort": "none"}`), keeping `openrouter/free` routing without enabling paid models.
4. **Prompt Versioning (`support-intent-v2`):**
   - Improved multilingual guidance for English, Telugu, and Romanized Telugu, clarified `product_info` vs `return_policy`, and distinguished `refund_status` from `refund_approval_requested` while preserving human escalation for complaints, damage, approvals, and genuine uncertainty.
5. **Programmatic Evaluation Metrics (`verify_llm_gateway.py`):**
   - Separated denominators: `intent_accuracy` (`intent_total=12`), `human_review_accuracy` (`human_review_total=15`), `risk_flag_accuracy` (`risk_flag_total=3`), `overall_pass_rate`, `successful_request_rate`, `timeout_rate`, `avg/median/p95/max` latency, and actual token sums.

---

## 2. Before vs After Live Performance Comparison

### OpenRouter (`openrouter/free`)
| Metric | Module 3.2 (Before) | Module 3.3 (After) | Change |
|---|---:|---:|---|
| Passed Cases | `11 / 15` (`73.3%`) | **`14 / 15` (`93.3%`)** | `+3` cases (`+20.0 pp`) |
| Intent Accuracy | `14 / 15` (`93.3%`)* | **`11 / 12` (`91.7%`)** *(1 `temporary_failure` on #15)* | Validated on `intent_total=12` |
| Human-Review Accuracy | `11 / 15` (`73.3%`) | **`14 / 15` (`93.3%`)** | `+20.0 pp` |
| Risk-Flag Accuracy | `3 / 3` (`100.0%`) | **`3 / 3` (`100.0%`)** | Preserved |
| Average Latency | `17,241.9 ms` | **`1,031.87 ms`** | **`-94.0%`** |
| Median / P95 Latency | N/A | **`818.0 ms` / `2,045 ms`** | Bounded |
| Maximum Latency | `146,428 ms` | **`2,587 ms`** | **`-98.2%`** |
| Total Output Tokens | `12,487+` *(4,131 max)* | **`496`** (`14` successful calls) | Reasoning trace eliminated |

### Gemini (`gemini-3.1-flash-lite`, `4s` Timeout)
| Metric | Module 3.2 (`8s` Timeout) | Module 3.3 (`4s` Timeout) | Notes |
|---|---:|---:|---|
| Passed Cases | `15 / 15` (`100.0%`) | **`14 / 15` (`93.3%`)** | Case `10_en_damage` hit `4s` timeout (`4,006 ms`) |
| Intent Accuracy | `15 / 15` | **`11 / 12` (`91.67%`)** | `1` timeout; `11/11` non-timeout intents correct |
| Human-Review Accuracy | `15 / 15` | **`14 / 15` (`93.33%`)** | `14/14` non-timeout reviews correct |
| Risk-Flag Accuracy | `3 / 3` (`100.0%`) | **`3 / 3` (`100.0%`)** | `100%` |
| Timeout Rate | `0.0%` | **`6.67%` (`1/15`)** | Strict `4s` deadline enforced |
| Avg / Median / P95 / Max Latency | `746.1` / N/A / N/A / `1,421 ms` | **`1,021.47` / `810.0` / `1,462` / `4,006 ms`** | — |
| Token Usage | `1,270` in / `557` out | **`3,682` in / `543` out** | Prompt `v2` input tokens |

---

## 3. Remaining Limitations

- **Free-Tier Variability:** OpenRouter `:free` models can still return occasional `429`/`503` `temporary_failure` responses (observed on case `15_en_other` in `204 ms`), and Gemini free-tier latency can occasionally exceed `4s` (observed on case `10_en_damage` at `4,006 ms`). In production-like gateway routing, a `4s` Gemini timeout triggers the `6s` OpenRouter fallback within the `10s` total budget.
- **No Paid Fallback:** Paid models and paid billing remain strictly disabled.
