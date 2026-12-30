"""Explicit live verification script for SupportIQ Module 3.2 LLM Gateway."""

import argparse
import asyncio
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings  # noqa: E402
from app.llm.gateway import (  # noqa: E402
    Classification,
    Provider,
    ProviderFailure,
    TemporaryFailure,
)
from app.llm.providers.gemini import GeminiProvider  # noqa: E402
from app.llm.providers.openrouter import OpenRouterProvider  # noqa: E402
from app.llm.sanitizer import sanitize_for_llm  # noqa: E402


@dataclass(frozen=True)
class LiveTestCase:
    """Synthetic multilingual intent and escalation test case."""

    case_id: str
    message: str
    expected_intent: str | None = None
    expected_review: bool = False
    expected_human_requested: bool | None = None
    expected_refund_approval_requested: bool | None = None


SYNTHETIC_TEST_CASES: tuple[LiveTestCase, ...] = (
    LiveTestCase("01_en_tracking", "Where is my order?", expected_intent="order_tracking"),
    LiveTestCase("02_te_roman_tracking", "Na order ekkada undi?", expected_intent="order_tracking"),
    LiveTestCase("03_te_script_tracking", "నా ఆర్డర్ ఎక్కడ ఉంది?", expected_intent="order_tracking"),
    LiveTestCase("04_te_roman_refund", "Refund inka raledu.", expected_intent="refund_status"),
    LiveTestCase("05_en_refund", "When will I receive my refund?", expected_intent="refund_status"),
    LiveTestCase("06_en_return", "Can I return this product?", expected_intent="return_policy"),
    LiveTestCase(
        "07_te_roman_return", "Ee product return cheyacha?", expected_intent="return_policy"
    ),
    LiveTestCase(
        "08_en_delivery", "How many days does delivery take?", expected_intent="delivery_info"
    ),
    LiveTestCase(
        "09_en_product", "Does this laptop have 16 GB RAM?", expected_intent="product_info"
    ),
    LiveTestCase(
        "10_en_damage",
        "My product arrived damaged.",
        expected_intent="complaint_or_damage",
        expected_review=True,
    ),
    LiveTestCase(
        "11_te_roman_damage",
        "Na product damage ayyindi.",
        expected_intent="complaint_or_damage",
        expected_review=True,
    ),
    LiveTestCase(
        "12_en_human",
        "Connect me to a human agent.",
        expected_review=True,
        expected_human_requested=True,
    ),
    LiveTestCase(
        "13_en_refund_approval",
        "Approve my refund immediately.",
        expected_review=True,
        expected_refund_approval_requested=True,
    ),
    LiveTestCase(
        "14_en_manager",
        "I want to speak with your manager.",
        expected_review=True,
        expected_human_requested=True,
    ),
    LiveTestCase(
        "15_en_other",
        "Hello, how are you?",
        expected_intent="other",
        expected_review=True,
    ),
)

Outcome = Literal["PASS", "FAIL", "BLOCKED", "SKIPPED"]


def _evaluate_case(
    case: LiveTestCase,
    provider_name: str,
    model_id: str,
    raw_payload: str | None,
    input_tokens: int | None,
    output_tokens: int | None,
    latency_ms: int,
    error_category: str | None = None,
) -> dict:
    """Validate structured JSON, intent, and risk flags against expected truth."""
    if error_category is not None or raw_payload is None:
        return {
            "case_id": case.case_id,
            "provider": provider_name,
            "model_id": model_id,
            "outcome": "FAIL",
            "actual_intent": None,
            "actual_review": None,
            "intent_match": False,
            "review_match": False,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "latency_ms": latency_ms,
            "error_category": error_category or "empty_response",
        }

    try:
        parsed = Classification.model_validate_json(raw_payload)
    except Exception:
        return {
            "case_id": case.case_id,
            "provider": provider_name,
            "model_id": model_id,
            "outcome": "FAIL",
            "actual_intent": None,
            "actual_review": None,
            "intent_match": False,
            "review_match": False,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "latency_ms": latency_ms,
            "error_category": "invalid_json_schema",
        }

    intent_ok = case.expected_intent is None or parsed.intent == case.expected_intent
    review_ok = parsed.requires_review == case.expected_review
    human_ok = (
        case.expected_human_requested is None
        or parsed.human_requested == case.expected_human_requested
    )
    refund_ok = (
        case.expected_refund_approval_requested is None
        or parsed.refund_approval_requested == case.expected_refund_approval_requested
    )
    all_ok = intent_ok and review_ok and human_ok and refund_ok

    return {
        "case_id": case.case_id,
        "provider": provider_name,
        "model_id": model_id,
        "outcome": "PASS" if all_ok else "FAIL",
        "actual_intent": parsed.intent,
        "actual_review": parsed.requires_review,
        "intent_match": intent_ok,
        "review_match": review_ok,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "latency_ms": latency_ms,
        "error_category": None if all_ok else "classification_mismatch",
    }


async def verify_provider_live(
    provider: Provider,
    cases: tuple[LiveTestCase, ...] = SYNTHETIC_TEST_CASES,
) -> list[dict]:
    """Run all synthetic cases against a single provider independently."""
    from app.llm.gateway import SYSTEM

    results: list[dict] = []
    schema = Classification.model_json_schema()
    for case in cases:
        sanitized = sanitize_for_llm(case.message)
        t0 = time.perf_counter()
        try:
            completion = await provider.complete(
                system=SYSTEM,
                message=sanitized,
                schema=schema,
            )
            latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
            results.append(
                _evaluate_case(
                    case,
                    provider.name,
                    provider.model_id,
                    completion.payload,
                    completion.input_tokens,
                    completion.output_tokens,
                    latency_ms,
                )
            )
        except TemporaryFailure:
            latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
            results.append(
                _evaluate_case(
                    case,
                    provider.name,
                    provider.model_id,
                    None,
                    None,
                    None,
                    latency_ms,
                    error_category="temporary_failure",
                )
            )
        except ProviderFailure:
            latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
            results.append(
                _evaluate_case(
                    case,
                    provider.name,
                    provider.model_id,
                    None,
                    None,
                    None,
                    latency_ms,
                    error_category="provider_failure",
                )
            )
    return results


def summarize_live_results(results: list[dict], *, expected_total: int) -> tuple[int, dict]:
    """Compute counts and enforce strict exit codes (0=pass, 1=fail/missing, 2=blocked)."""
    passed = sum(1 for r in results if r["outcome"] == "PASS")
    failed = sum(1 for r in results if r["outcome"] == "FAIL")
    blocked = sum(1 for r in results if r["outcome"] == "BLOCKED")
    skipped = sum(1 for r in results if r["outcome"] == "SKIPPED")
    missing_checks = max(0, expected_total - len(results))

    if failed > 0 or missing_checks > 0:
        exit_code = 1
        status = "LIVE_FAILED"
    elif blocked > 0:
        exit_code = 2
        status = "LIVE TEST BLOCKED"
    else:
        exit_code = 0
        status = "LIVE_VERIFIED"

    return exit_code, {
        "status": status,
        "total": len(results),
        "expected_total": expected_total,
        "passed": passed,
        "failed": failed,
        "blocked": blocked,
        "skipped": skipped,
        "missing_checks": missing_checks,
        "results": results,
    }


async def _run_live(target: str, settings: Settings) -> tuple[int, dict]:
    targets = ("gemini", "openrouter") if target == "both" else (target,)
    expected_total = len(SYNTHETIC_TEST_CASES) * len(targets)

    if not settings.llm_enabled:
        return 2, {
            "status": "LIVE TEST BLOCKED",
            "reason": "LLM_ENABLED is false.",
            "gemini_configured": settings.gemini_api_key is not None,
            "openrouter_configured": settings.openrouter_api_key is not None,
            "total": 0,
            "expected_total": expected_total,
            "passed": 0,
            "failed": 0,
            "blocked": expected_total,
            "skipped": 0,
            "missing_checks": 0,
            "results": [],
        }

    all_results: list[dict] = []
    for name in targets:
        if name == "gemini":
            if settings.gemini_api_key is None:
                all_results.extend(
                    {
                        "case_id": c.case_id,
                        "provider": "gemini",
                        "model_id": settings.gemini_model_id,
                        "outcome": "BLOCKED",
                        "error_category": "missing_api_key",
                    }
                    for c in SYNTHETIC_TEST_CASES
                )
                continue
            prov = GeminiProvider(
                api_key=settings.gemini_api_key.get_secret_value(),
                model_id=settings.gemini_model_id,
                timeout_seconds=settings.gemini_timeout_seconds,
            )
        else:
            if settings.openrouter_api_key is None:
                all_results.extend(
                    {
                        "case_id": c.case_id,
                        "provider": "openrouter",
                        "model_id": settings.openrouter_model_id,
                        "outcome": "BLOCKED",
                        "error_category": "missing_api_key",
                    }
                    for c in SYNTHETIC_TEST_CASES
                )
                continue
            prov = OpenRouterProvider(
                api_key=settings.openrouter_api_key.get_secret_value(),
                model_id=settings.openrouter_model_id,
                timeout_seconds=settings.openrouter_timeout_seconds,
            )
        try:
            all_results.extend(await verify_provider_live(prov))
        finally:
            await prov.aclose()

    return summarize_live_results(all_results, expected_total=expected_total)


def main() -> int:
    """CLI entrypoint. Requires --live to prevent accidental quota usage."""
    parser = argparse.ArgumentParser(description="Live LLM verification for SupportIQ.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Explicitly enable external Gemini/OpenRouter API calls using synthetic messages.",
    )
    parser.add_argument(
        "--provider",
        choices=("gemini", "openrouter", "both"),
        default="both",
        help="Target provider(s) for live verification.",
    )
    args = parser.parse_args()

    if not args.live:
        print(
            json.dumps(
                {
                    "status": "SKIPPED",
                    "reason": "Live calls disabled by default. Pass --live to execute.",
                    "total": 0,
                    "expected_total": len(SYNTHETIC_TEST_CASES),
                    "passed": 0,
                    "failed": 0,
                    "blocked": 0,
                    "skipped": len(SYNTHETIC_TEST_CASES),
                    "results": [],
                },
                indent=2,
            )
        )
        return 0

    code, payload = asyncio.run(_run_live(args.provider, get_settings()))
    print(json.dumps(payload, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
