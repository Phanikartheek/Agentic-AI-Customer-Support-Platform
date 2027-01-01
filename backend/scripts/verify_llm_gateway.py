"""Explicit live verification script for SupportIQ Module 3.2 LLM Gateway."""

import argparse
import asyncio
import json
import statistics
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
            "intent_expected": case.expected_intent is not None,
            "intent_match": False if case.expected_intent is not None else None,
            "review_match": False,
            "risk_flag_expected": (
                case.expected_human_requested is not None
                or case.expected_refund_approval_requested is not None
            ),
            "risk_flag_match": (
                False
                if (
                    case.expected_human_requested is not None
                    or case.expected_refund_approval_requested is not None
                )
                else None
            ),
            "request_succeeded": False,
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
            "intent_expected": case.expected_intent is not None,
            "intent_match": False if case.expected_intent is not None else None,
            "review_match": False,
            "risk_flag_expected": (
                case.expected_human_requested is not None
                or case.expected_refund_approval_requested is not None
            ),
            "risk_flag_match": (
                False
                if (
                    case.expected_human_requested is not None
                    or case.expected_refund_approval_requested is not None
                )
                else None
            ),
            "request_succeeded": False,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "latency_ms": latency_ms,
            "error_category": "invalid_json_schema",
        }

    intent_expected = case.expected_intent is not None
    intent_ok = (parsed.intent == case.expected_intent) if intent_expected else None
    review_ok = parsed.requires_review == case.expected_review
    risk_expected = (
        case.expected_human_requested is not None
        or case.expected_refund_approval_requested is not None
    )
    human_ok = (
        case.expected_human_requested is None
        or parsed.human_requested == case.expected_human_requested
    )
    refund_ok = (
        case.expected_refund_approval_requested is None
        or parsed.refund_approval_requested == case.expected_refund_approval_requested
    )
    risk_ok = (human_ok and refund_ok) if risk_expected else None
    all_ok = (intent_ok is not False) and review_ok and (risk_ok is not False)

    return {
        "case_id": case.case_id,
        "provider": provider_name,
        "model_id": model_id,
        "outcome": "PASS" if all_ok else "FAIL",
        "actual_intent": parsed.intent,
        "actual_review": parsed.requires_review,
        "intent_expected": intent_expected,
        "intent_match": intent_ok,
        "review_match": review_ok,
        "risk_flag_expected": risk_expected,
        "risk_flag_match": risk_ok,
        "request_succeeded": True,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "latency_ms": latency_ms,
        "error_category": None if all_ok else "classification_mismatch",
    }


async def verify_provider_live(
    provider: Provider,
    cases: tuple[LiveTestCase, ...] = SYNTHETIC_TEST_CASES,
    *,
    timeout_seconds: float | None = None,
) -> list[dict]:
    """Run all synthetic cases against a single provider with strict per-call timeout."""
    from app.llm.gateway import SYSTEM

    results: list[dict] = []
    schema = Classification.model_json_schema()
    for case in cases:
        sanitized = sanitize_for_llm(case.message)
        t0 = time.perf_counter()
        try:
            if timeout_seconds is not None:
                async with asyncio.timeout(timeout_seconds):
                    completion = await provider.complete(
                        system=SYSTEM, message=sanitized, schema=schema
                    )
            else:
                completion = await provider.complete(
                    system=SYSTEM, message=sanitized, schema=schema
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
        except TimeoutError:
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
                    error_category="timeout",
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


def _safe_rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den > 0 else None


def summarize_live_results(results: list[dict], *, expected_total: int) -> tuple[int, dict]:
    """Compute counts, separated metric denominators, latency percentiles, and exit codes."""
    total = len(results)
    passed = sum(1 for r in results if r["outcome"] == "PASS")
    failed = sum(1 for r in results if r["outcome"] == "FAIL")
    blocked = sum(1 for r in results if r["outcome"] == "BLOCKED")
    skipped = sum(1 for r in results if r["outcome"] == "SKIPPED")
    missing_checks = max(0, expected_total - total)

    intent_cases = [r for r in results if r.get("intent_expected")]
    intent_hits = sum(1 for r in intent_cases if r.get("intent_match") is True)
    review_cases = [r for r in results if r.get("review_match") is not None]
    review_hits = sum(1 for r in review_cases if r.get("review_match") is True)
    risk_cases = [r for r in results if r.get("risk_flag_expected")]
    risk_hits = sum(1 for r in risk_cases if r.get("risk_flag_match") is True)
    req_ok = sum(1 for r in results if r.get("request_succeeded") is True)
    timeouts = sum(1 for r in results if r.get("error_category") == "timeout")

    latencies = sorted(
        r["latency_ms"] for r in results if isinstance(r.get("latency_ms"), int | float)
    )
    if latencies:
        avg_lat = round(sum(latencies) / len(latencies), 2)
        med_lat = round(float(statistics.median(latencies)), 2)
        p95_idx = min(len(latencies) - 1, max(0, int(0.95 * (len(latencies) - 1) + 0.5)))
        p95_lat = latencies[p95_idx]
        max_lat = latencies[-1]
    else:
        avg_lat = med_lat = p95_lat = max_lat = None

    in_tok = sum(r["input_tokens"] for r in results if isinstance(r.get("input_tokens"), int))
    out_tok = sum(r["output_tokens"] for r in results if isinstance(r.get("output_tokens"), int))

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
        "total": total,
        "expected_total": expected_total,
        "passed": passed,
        "failed": failed,
        "blocked": blocked,
        "skipped": skipped,
        "missing_checks": missing_checks,
        "metrics": {
            "intent_accuracy": _safe_rate(intent_hits, len(intent_cases)),
            "intent_correct": intent_hits,
            "intent_total": len(intent_cases),
            "human_review_accuracy": _safe_rate(review_hits, len(review_cases)),
            "human_review_correct": review_hits,
            "human_review_total": len(review_cases),
            "risk_flag_accuracy": _safe_rate(risk_hits, len(risk_cases)),
            "risk_flag_correct": risk_hits,
            "risk_flag_total": len(risk_cases),
            "overall_pass_rate": _safe_rate(passed, total),
            "successful_request_rate": _safe_rate(req_ok, total),
            "timeout_rate": _safe_rate(timeouts, total),
            "avg_latency_ms": avg_lat,
            "median_latency_ms": med_lat,
            "p95_latency_ms": p95_lat,
            "max_latency_ms": max_lat,
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "total_tokens": in_tok + out_tok,
        },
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
            call_timeout = settings.gemini_timeout_seconds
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
                max_tokens=settings.openrouter_max_tokens,
                disable_reasoning=settings.openrouter_disable_reasoning,
            )
            call_timeout = settings.openrouter_timeout_seconds
        try:
            all_results.extend(await verify_provider_live(prov, timeout_seconds=call_timeout))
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
