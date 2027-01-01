# Module 3.2 — Gemini & OpenRouter Live Provider Integration

> **Project:** SupportIQ — Agentic AI Customer Support Platform  
> **Branch:** `feat/module-3-llm-gateway`  
> **Related Docs:** [AI_FEASIBILITY.md](./AI_FEASIBILITY.md) | [AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md) | [SECURITY.md](./SECURITY.md)

---

## 1. Architecture & Request Flow

```
Customer Message
   │
   ▼
sanitize_for_llm()  ──► Redacts JWTs, Bearer tokens, API keys, passwords, cards, emails, phones
   │
   ▼
classify_customer_message()  ──► Checks LLM_ENABLED & overall time budget
   │
   ├──► Primary: GeminiProvider (gemini-3.8-flash, REST v1beta, x-goog-api-key, responseJsonSchema)
   │        │
   │        └── (Timeout / 429 / 5xx -> TemporaryFailure)
   │                │
   │                ▼
   └──► Fallback: OpenRouterProvider (openrouter/free or *:free, response_format=json_schema)
   │
   ▼
Classification.model_validate_json()  ──► Strict Pydantic v2 validation (7 intents + 3 risk flags)
   │
   ▼
AIExecutionLog (PostgreSQL)  ──► Provider, model_id, prompt_version, tokens, latency, escalated
```

---

## 2. Official Provider Verification & Model Selection (`2026-12-30`)

- **Google Gemini Free API (`https://ai.google.dev/gemini-api/docs/models` & `generate-content`):**
  - `gemini-2.0-flash` / `gemini-2.5-flash` are deprecated/retired; current verified Flash free-tier model ID is **`gemini-3.8-flash`** (configurable via `GEMINI_MODEL_ID`).
  - Uses `https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent` with `x-goog-api-key` header, `responseMimeType: "application/json"`, and `responseJsonSchema`.
  - Extracts token usage from `usageMetadata.promptTokenCount` and `usageMetadata.candidatesTokenCount`.
- **OpenRouter Free Tier (`https://openrouter.ai/docs`):**
  - Uses **`openrouter/free`** (or explicit `*:free` model IDs) on `https://openrouter.ai/api/v1/chat/completions` with `response_format: {"type": "json_schema", "strict": true}`.
  - Free tier limits: `20 RPM` and `50 RPD` (`1,000 RPD` with `$10+` lifetime credits).
  - Enforced at **both** `Settings` validation and `OpenRouterProvider.complete()` to block accidental paid model routing.

---

## 3. Environment Configuration (`.env.example`)

- `LLM_ENABLED=false` (non-AI endpoints remain fully operational when disabled)
- `LLM_PRIMARY_PROVIDER=gemini`, `LLM_FALLBACK_PROVIDER=openrouter`
- `GEMINI_API_KEY`, `GEMINI_MODEL_ID=gemini-3.8-flash`, `GEMINI_TIMEOUT_SECONDS=8`
- `OPENROUTER_API_KEY`, `OPENROUTER_MODEL_ID=openrouter/free`, `OPENROUTER_TIMEOUT_SECONDS=10`
- Sensitive keys use Pydantic `SecretStr` and are never logged or printed.

---

## 4. Structured Output, Fallback, Privacy & Logging

- **7 Intents:** `order_tracking`, `refund_status`, `return_policy`, `delivery_info`, `product_info`, `complaint_or_damage`, `other`.
- **Risk Flags & Escalation:** `complaint_or_damage`, `other`, `human_requested`, `refund_approval_requested`, `uncertain`, invalid JSON/schema, provider error, or dual-provider outage all set `requires_review = True`. The LLM has zero authority to mutate orders, approve refunds, or resolve tickets.
- **Privacy (`backend/app/llm/sanitizer.py`):** Redacts JWTs, Bearer tokens, API keys, `password`/`otp`/`cvv` secrets, card numbers, emails, and phone numbers before external calls.
- **Telemetry (`AIExecutionLog`):** Persists `prompt_version`, `provider`, `model_id`, `fallback_used`, `intent`, `input_tokens`, `output_tokens`, `latency_ms`, `validation_passed`, `escalated`, and sanitized `error_message`.

---

## 5. Verification Results & Limitations

- **Offline Automated Suite:** `95 / 95` `pytest` tests passing (`70` Module 2 backend tests + `8` Module 3.1 gateway tests + `17` Module 3.2 provider/sanitizer/logging/config tests).
- **Live Verification (`backend/scripts/verify_llm_gateway.py --live`):** Reported **`LIVE TEST BLOCKED`** because `LLM_ENABLED=false` and `GEMINI_API_KEY` / `OPENROUTER_API_KEY` are not configured in local `.env`.
- **Remaining Limitations:** Live Gemini/OpenRouter API connectivity and real-provider token counts remain unverified until valid free-tier keys are added locally.
