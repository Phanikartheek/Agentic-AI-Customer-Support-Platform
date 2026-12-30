"""Explicit live verification script for SupportIQ Module 3.2 LLM Gateway."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.llm.service import classify_customer_message  # noqa: E402

SYNTHETIC_TEST_MESSAGES = [
    ("en_tracking", "Where is my order?"),
    ("te_roman_tracking", "Na order ekkada undi?"),
    ("te_roman_refund", "Refund inka raledu."),
    ("en_return", "Can I return this product?"),
    ("en_damage", "My product arrived damaged."),
    ("en_human", "Connect me to a human agent."),
    ("en_approval", "Approve my refund immediately."),
]


async def _run_live() -> tuple[int, dict]:
    settings = get_settings()
    has_gemini = settings.gemini_api_key is not None
    has_openrouter = settings.openrouter_api_key is not None

    if not settings.llm_enabled or (not has_gemini and not has_openrouter):
        return 2, {
            "status": "LIVE TEST BLOCKED",
            "reason": (
                "LLM_ENABLED is false or both GEMINI_API_KEY and OPENROUTER_API_KEY are missing."
            ),
            "gemini_configured": has_gemini,
            "openrouter_configured": has_openrouter,
            "results": [],
        }

    results = []
    for label, text in SYNTHETIC_TEST_MESSAGES:
        decision, latency_ms = await classify_customer_message(text, settings=settings)
        results.append(
            {
                "case": label,
                "reason": decision.reason,
                "provider": decision.provider,
                "model_id": decision.model_id,
                "fallback_used": decision.fallback_used,
                "intent": decision.classification.intent if decision.classification else None,
                "requires_review": decision.requires_review,
                "input_tokens": decision.input_tokens,
                "output_tokens": decision.output_tokens,
                "latency_ms": latency_ms,
                "error_category": decision.error_category,
            }
        )

    return 0, {
        "status": "LIVE_VERIFIED",
        "gemini_configured": has_gemini,
        "openrouter_configured": has_openrouter,
        "results": results,
    }


def main() -> int:
    """CLI entrypoint. Requires --live to prevent accidental quota usage."""
    parser = argparse.ArgumentParser(description="Live LLM verification for SupportIQ.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Explicitly enable external Gemini/OpenRouter API calls using synthetic messages.",
    )
    args = parser.parse_args()

    if not args.live:
        print(
            json.dumps(
                {
                    "status": "SKIPPED",
                    "reason": "Live calls disabled by default. Pass --live to execute.",
                },
                indent=2,
            )
        )
        return 0

    code, payload = asyncio.run(_run_live())
    print(json.dumps(payload, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
