"""High-level LLM classification service with sanitization and AIExecutionLog persistence."""

import time
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.llm.gateway import Decision, Provider, classify
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.openrouter import OpenRouterProvider
from app.llm.sanitizer import sanitize_for_llm
from app.models.audit import AIExecutionLog


def build_llm_providers(settings: Settings) -> tuple[Provider, Provider]:
    """Build primary and fallback provider adapters from validated settings."""
    gemini = GeminiProvider(
        api_key=(settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None),
        model_id=settings.gemini_model_id,
        timeout_seconds=settings.gemini_timeout_seconds,
    )
    openrouter = OpenRouterProvider(
        api_key=(
            settings.openrouter_api_key.get_secret_value() if settings.openrouter_api_key else None
        ),
        model_id=settings.openrouter_model_id,
        timeout_seconds=settings.openrouter_timeout_seconds,
        max_tokens=settings.openrouter_max_tokens,
        disable_reasoning=settings.openrouter_disable_reasoning,
    )
    if settings.llm_primary_provider == "openrouter":
        return openrouter, gemini
    return gemini, openrouter


def _build_sanitized_error(decision: Decision, request_id: str | None) -> str | None:
    if decision.reason == "classified" and not decision.error_category:
        return None
    parts = [f"status={decision.reason}"]
    if decision.error_category:
        parts.append(f"category={decision.error_category}")
    if request_id:
        parts.append(f"request_id={request_id}")
    return " ".join(parts)


async def classify_customer_message(
    raw_message: str,
    *,
    settings: Settings,
    primary: Provider | None = None,
    fallback: Provider | None = None,
    db: AsyncSession | None = None,
    conversation_id: uuid.UUID | None = None,
    request_id: str | None = None,
) -> tuple[Decision, int]:
    """Sanitize input, enforce AI-disabled/timeout guards, and optionally log execution."""
    t0 = time.perf_counter()
    sanitized = sanitize_for_llm(raw_message)

    if not settings.llm_enabled:
        decision = Decision(
            reason="provider_error",
            provider="disabled",
            fallback_used=False,
            model_id="disabled",
            error_category="llm_disabled",
        )
        latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
    elif not sanitized:
        decision = Decision(
            reason="invalid_output",
            provider="sanitizer",
            fallback_used=False,
            model_id="none",
            error_category="empty_after_sanitization",
        )
        latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
    else:
        owns_providers = primary is None or fallback is None
        p1, p2 = (
            (primary, fallback)
            if (primary is not None and fallback is not None)
            else build_llm_providers(settings)
        )
        if settings.llm_primary_provider == "openrouter":
            primary_timeout = settings.openrouter_timeout_seconds
            fallback_timeout = settings.gemini_timeout_seconds
        else:
            primary_timeout = settings.gemini_timeout_seconds
            fallback_timeout = settings.openrouter_timeout_seconds
        try:
            decision = await classify(
                sanitized,
                p1,
                p2,
                timeout=primary_timeout,
                fallback_timeout=fallback_timeout,
                total_timeout=settings.llm_total_timeout_seconds,
            )
        finally:
            if owns_providers:
                for prov in (p1, p2):
                    aclose = getattr(prov, "aclose", None)
                    if aclose is not None:
                        await aclose()
        latency_ms = max(0, int((time.perf_counter() - t0) * 1000))

    if db is not None:
        log_row = AIExecutionLog(
            conversation_id=conversation_id,
            prompt_version=decision.prompt_version,
            provider=decision.provider[:32],
            model_id=(decision.model_id or "unknown")[:128],
            fallback_used=decision.fallback_used,
            intent=decision.classification.intent if decision.classification else None,
            input_tokens=decision.input_tokens if decision.input_tokens is not None else 0,
            output_tokens=decision.output_tokens if decision.output_tokens is not None else 0,
            latency_ms=latency_ms,
            validation_passed=decision.reason == "classified",
            escalated=decision.requires_review,
            error_message=_build_sanitized_error(decision, request_id),
        )
        db.add(log_row)
        await db.flush()

    return decision, latency_ms
