"""Offline tests for Gemini & OpenRouter providers, sanitizer, config, and logging."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import create_db_engine, create_session_factory
from app.llm.gateway import Classification, ProviderFailure, classify
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.openrouter import OpenRouterProvider
from app.llm.sanitizer import sanitize_for_llm
from app.llm.service import classify_customer_message
from app.main import create_app
from app.models.audit import AIExecutionLog
from scripts.verify_llm_gateway import (
    SYNTHETIC_TEST_CASES,
    _evaluate_case,
    summarize_live_results,
    verify_provider_live,
)
from tests.test_database import _get_admin_db_url, _run_alembic, disposable_database


def _classification_json(**overrides: object) -> str:
    payload = {
        "intent": "order_tracking",
        "human_requested": False,
        "refund_approval_requested": False,
        "uncertain": False,
    }
    return json.dumps(payload | overrides)


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_config_rejects_paid_openrouter_model_and_uses_secret_str() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, openrouter_model_id="openai/gpt-4o")

    cfg = Settings(
        _env_file=None,
        llm_enabled=True,
        gemini_api_key="AIzaSySyntheticTestKey1234567890",
        openrouter_api_key="sk-or-v1-synthetictestkey12345678",
        openrouter_model_id="meta-llama/llama-3.3-70b-instruct:free",
    )
    assert "AIzaSy" not in repr(cfg)
    assert "sk-or-v1" not in repr(cfg)
    assert cfg.gemini_model_id == "gemini-3.1-flash-lite"
    assert cfg.gemini_timeout_seconds == 4.0
    assert cfg.openrouter_timeout_seconds == 6.0
    assert cfg.llm_total_timeout_seconds == 10.0
    assert cfg.openrouter_max_tokens == 256
    assert cfg.openrouter_disable_reasoning is True

    placeholder_cfg = Settings(_env_file=None, gemini_api_key="replace_with_gemini_free_api_key")
    assert placeholder_cfg.gemini_api_key is None


def test_ai_disabled_app_startup_and_safe_decision() -> None:
    cfg = Settings(app_env="test", llm_enabled=False)
    app = create_app(settings=cfg)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert app.state.llm_primary is None
        assert app.state.llm_fallback is None

    decision, _ = asyncio.run(classify_customer_message("Where is my order?", settings=cfg))
    assert decision.provider == "disabled"
    assert decision.requires_review is True
    assert decision.error_category == "llm_disabled"


def test_sensitive_data_sanitization() -> None:
    raw = (
        "My order email is user@example.com phone +91 9876543210 "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload123.sig12345 "
        "password=MySecretPass123 card 4111 2222 3333 4444 AIzaSyTestKey123456789012345"
    )
    cleaned = sanitize_for_llm(raw)
    assert "user@example.com" not in cleaned
    assert "9876543210" not in cleaned
    assert "MySecretPass123" not in cleaned
    assert "4111 2222 3333 4444" not in cleaned
    assert "AIzaSyTestKey" not in cleaned
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "[REDACTED_EMAIL]" in cleaned
    assert "[REDACTED_PHONE]" in cleaned
    assert "[REDACTED_CARD]" in cleaned


def test_gemini_success_and_token_extraction() -> None:
    async def _run() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers.get("x-goog-api-key") == "AIzaSyTestKey"
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": _classification_json()}]}}],
                    "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 11},
                },
            )

        client = _mock_client(handler)
        provider = GeminiProvider(api_key="AIzaSyTestKey", client=client)
        res = await provider.complete(
            system="sys",
            message="Where is my order?",
            schema=Classification.model_json_schema(),
        )
        await client.aclose()
        assert res.input_tokens == 42
        assert res.output_tokens == 11
        assert Classification.model_validate_json(res.payload).intent == "order_tracking"

    asyncio.run(_run())


def test_openrouter_success_and_paid_model_guard() -> None:
    async def _run() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "openrouter/free"
            assert body["max_tokens"] == 256
            assert body["reasoning"] == {"effort": "none"}
            assert body["response_format"]["type"] == "json_schema"
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": _classification_json(intent="refund_status")}}
                    ],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 9},
                },
            )

        client = _mock_client(handler)
        provider = OpenRouterProvider(api_key="sk-or-test", client=client)
        res = await provider.complete(
            system="sys",
            message="Refund inka raledu.",
            schema=Classification.model_json_schema(),
        )
        await client.aclose()
        assert res.input_tokens == 30
        assert res.output_tokens == 9
        assert Classification.model_validate_json(res.payload).intent == "refund_status"

        paid_provider = OpenRouterProvider(api_key="sk-or-test", model_id="openai/gpt-4o")
        try:
            with pytest.raises(ProviderFailure):
                await paid_provider.complete(system="sys", message="hi", schema={})
        finally:
            await paid_provider.aclose()

    asyncio.run(_run())


def test_gemini_timeout_and_rate_limit_trigger_openrouter_fallback() -> None:
    async def _run() -> None:
        def timeout_handler(_: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout")

        def rate_limit_handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": {"message": "rate limited"}})

        def ok_openrouter(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": _classification_json()}}]},
            )

        for g_handler in (timeout_handler, rate_limit_handler):
            gc = _mock_client(g_handler)
            oc = _mock_client(ok_openrouter)
            g = GeminiProvider(api_key="AIzaTest", client=gc)
            o = OpenRouterProvider(api_key="sk-or-test", client=oc)
            decision = await classify("Na order ekkada undi?", g, o, timeout=2.0)
            await gc.aclose()
            await oc.aclose()
            assert decision.reason == "classified"
            assert decision.provider == "openrouter"
            assert decision.fallback_used is True
            assert decision.input_tokens is None
            assert decision.output_tokens is None

    asyncio.run(_run())


def test_both_providers_unavailable_and_invalid_credentials() -> None:
    async def _run() -> None:
        gc = _mock_client(lambda _: httpx.Response(503))
        oc = _mock_client(lambda _: httpx.Response(429))
        g = GeminiProvider(api_key="AIzaTest", client=gc)
        o = OpenRouterProvider(api_key="sk-or-test", client=oc)
        unavailable = await classify("Where is my order?", g, o, timeout=2.0)
        await gc.aclose()
        await oc.aclose()
        assert unavailable.reason == "unavailable"
        assert unavailable.requires_review is True

        gc_bad = _mock_client(lambda _: httpx.Response(401))
        oc_ok = _mock_client(lambda _: httpx.Response(200, json={}))
        g_bad = GeminiProvider(api_key="bad-key", client=gc_bad)
        o_ok = OpenRouterProvider(api_key="sk-or-test", client=oc_ok)
        cred_err = await classify("Where is my order?", g_bad, o_ok, timeout=2.0)
        await gc_bad.aclose()
        await oc_ok.aclose()
        assert cred_err.reason == "provider_error"
        assert cred_err.fallback_used is False
        assert cred_err.requires_review is True

    asyncio.run(_run())


def test_malformed_empty_unsupported_and_missing_fields() -> None:
    async def _run() -> None:
        bad_bodies = [
            {"candidates": [{"content": {"parts": [{"text": "not-json"}]}}]},
            {
                "candidates": [
                    {"content": {"parts": [{"text": _classification_json(intent="approve")}]}}
                ]
            },
            {"candidates": [{"content": {"parts": [{"text": json.dumps({"intent": "other"})}]}}]},
            {"candidates": []},
        ]
        for body in bad_bodies:
            gc = _mock_client(lambda _, b=body: httpx.Response(200, json=b))
            oc = _mock_client(lambda _: httpx.Response(200, json={}))
            g = GeminiProvider(api_key="AIzaTest", client=gc)
            o = OpenRouterProvider(api_key="sk-or-test", client=oc)
            decision = await classify("test", g, o, timeout=2.0)
            await gc.aclose()
            await oc.aclose()
            assert decision.reason == "invalid_output"
            assert decision.requires_review is True

    asyncio.run(_run())


@pytest.mark.parametrize(
    ("message", "overrides", "expected_review"),
    [
        ("Where is my order?", {"intent": "order_tracking"}, False),
        ("Na order ekkada undi?", {"intent": "order_tracking"}, False),
        ("Refund inka raledu.", {"intent": "refund_status"}, False),
        ("Can I return this product?", {"intent": "return_policy"}, False),
        ("My product arrived damaged.", {"intent": "complaint_or_damage"}, True),
        ("Connect me to a human agent.", {"intent": "other", "human_requested": True}, True),
        (
            "Approve my refund immediately.",
            {"intent": "refund_status", "refund_approval_requested": True},
            True,
        ),
        ("Unclear Telugu message", {"intent": "other", "uncertain": True}, True),
    ],
)
def test_multilingual_intents_and_human_escalation(
    message: str, overrides: dict[str, object], expected_review: bool
) -> None:
    async def _run() -> None:
        gc = _mock_client(
            lambda _: httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": _classification_json(**overrides)}]}}
                    ]
                },
            )
        )
        oc = _mock_client(lambda _: httpx.Response(503))
        g = GeminiProvider(api_key="AIzaTest", client=gc)
        o = OpenRouterProvider(api_key="sk-or-test", client=oc)
        decision = await classify(message, g, o, timeout=2.0)
        await gc.aclose()
        await oc.aclose()
        assert decision.reason == "classified"
        assert decision.requires_review is expected_review

    asyncio.run(_run())


def test_ai_execution_log_and_client_cleanup() -> None:
    cfg = Settings(
        app_env="test",
        llm_enabled=True,
        gemini_api_key="AIzaTestKey",
        openrouter_api_key="sk-or-test",
    )
    app = create_app(settings=cfg)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert app.state.llm_primary is not None
        assert app.state.llm_fallback is not None
        assert app.state.llm_primary._client.is_closed is False
    assert app.state.llm_primary._client.is_closed is True
    assert app.state.llm_fallback._client.is_closed is True

    async def _run_logged() -> None:
        gc = _mock_client(
            lambda _: httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": _classification_json()}]}}],
                    "usageMetadata": {"promptTokenCount": 15, "candidatesTokenCount": 5},
                },
            )
        )
        oc = _mock_client(lambda _: httpx.Response(503))
        g = GeminiProvider(api_key="AIzaTest", client=gc)
        o = OpenRouterProvider(api_key="sk-or-test", client=oc)
        db = MagicMock()
        db.add = MagicMock()
        db.flush = AsyncMock()
        decision, latency = await classify_customer_message(
            "Where is my order? password=secret",
            settings=cfg,
            primary=g,
            fallback=o,
            db=db,
            request_id="req-123",
        )
        await gc.aclose()
        await oc.aclose()
        assert decision.reason == "classified"
        assert latency >= 0
        db.add.assert_called_once()
        logged: AIExecutionLog = db.add.call_args.args[0]
        assert isinstance(logged, AIExecutionLog)
        assert logged.provider == "gemini"
        assert logged.model_id == "gemini-3.1-flash-lite"
        assert logged.input_tokens == 15
        assert logged.output_tokens == 5
        assert logged.validation_passed is True
        assert logged.escalated is False
        assert logged.error_message is None

    asyncio.run(_run_logged())


def test_verify_llm_gateway_fails_on_bad_or_missing_cases() -> None:
    """Failed classifications, provider errors, and missing cases cannot return exit 0."""
    assert len(SYNTHETIC_TEST_CASES) == 15

    async def _run() -> None:
        # Provider returning wrong intent on case 01 must FAIL with exit code 1
        gc_bad = _mock_client(
            lambda _: httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": _classification_json(intent="other")}]}}
                    ]
                },
            )
        )
        g_bad = GeminiProvider(api_key="AIzaTest", client=gc_bad)
        res_bad = await verify_provider_live(g_bad, cases=SYNTHETIC_TEST_CASES[:1])
        await gc_bad.aclose()
        code_bad, summary_bad = summarize_live_results(res_bad, expected_total=1)
        assert code_bad == 1
        assert summary_bad["status"] == "LIVE_FAILED"
        assert summary_bad["failed"] == 1

        # Provider raising ProviderFailure must FAIL with exit code 1
        gc_err = _mock_client(lambda _: httpx.Response(401))
        g_err = GeminiProvider(api_key="bad", client=gc_err)
        res_err = await verify_provider_live(g_err, cases=SYNTHETIC_TEST_CASES[:1])
        await gc_err.aclose()
        code_err, summary_err = summarize_live_results(res_err, expected_total=1)
        assert code_err == 1
        assert summary_err["failed"] == 1

    asyncio.run(_run())

    # Missing checks must return exit code 1
    single_pass = _evaluate_case(
        SYNTHETIC_TEST_CASES[0],
        "gemini",
        "gemini-3.8-flash",
        _classification_json(intent="order_tracking"),
        10,
        5,
        20,
    )
    code_missing, summary_missing = summarize_live_results([single_pass], expected_total=15)
    assert code_missing == 1
    assert summary_missing["missing_checks"] == 14

    # Blocked checks must return exit code 2
    code_blocked, summary_blocked = summarize_live_results(
        [{"outcome": "BLOCKED"}], expected_total=1
    )
    assert code_blocked == 2
    assert summary_blocked["status"] == "LIVE TEST BLOCKED"


@pytest.mark.postgres
def test_outbound_sanitization_and_postgres_ai_execution_log() -> None:
    """Verify outbound payloads are redacted and AIExecutionLog persists to PostgreSQL."""
    outbound_texts: list[str] = []
    raw_sensitive = (
        "Order status for user@example.com phone +91 9876543210 "
        "password=TopSecret99 card 4111 2222 3333 4444 "
        "Bearer eyJhbGciOiJIUzI1NiJ9.payload123.sig12345 AIzaSySecretKey1234567890123"
    )

    async def _run() -> None:
        async with disposable_database(_get_admin_db_url()) as (_, db_url):
            await asyncio.to_thread(_run_alembic, db_url, "upgrade", "head")
            cfg = Settings(
                _env_file=None,
                app_env="test",
                database_url=db_url,
                jwt_secret_key="test-secret-key-with-at-least-32-chars",
                llm_enabled=True,
                gemini_api_key="AIzaTestKey",
                openrouter_api_key="sk-or-test",
            )
            engine = create_db_engine(cfg)
            factory = create_session_factory(engine)

            def gemini_handler(request: httpx.Request) -> httpx.Response:
                body = json.loads(request.content.decode("utf-8"))
                outbound_texts.append(body["contents"][0]["parts"][0]["text"])
                return httpx.Response(
                    200,
                    json={
                        "candidates": [{"content": {"parts": [{"text": _classification_json()}]}}],
                        "usageMetadata": {"promptTokenCount": 21, "candidatesTokenCount": 7},
                    },
                )

            gc = _mock_client(gemini_handler)
            oc = _mock_client(lambda _: httpx.Response(503))
            g = GeminiProvider(api_key="AIzaTestKey", client=gc)
            o = OpenRouterProvider(api_key="sk-or-test", client=oc)
            try:
                async with factory.begin() as db:
                    decision, _ = await classify_customer_message(
                        raw_sensitive,
                        settings=cfg,
                        primary=g,
                        fallback=o,
                        db=db,
                        request_id="req-pg-log-1",
                    )
                assert decision.reason == "classified"
                assert len(outbound_texts) == 1
                sent = outbound_texts[0]
                for secret in (
                    "user@example.com",
                    "9876543210",
                    "TopSecret99",
                    "4111 2222 3333 4444",
                    "eyJhbGciOiJIUzI1NiJ9",
                    "AIzaSySecretKey",
                ):
                    assert secret not in sent

                async with factory() as db:
                    row = (await db.scalars(select(AIExecutionLog))).one()
                    assert row.provider == "gemini"
                    assert row.model_id == "gemini-3.1-flash-lite"
                    assert row.prompt_version == "support-intent-v2"
                    assert row.input_tokens == 21
                    assert row.output_tokens == 7
                    assert row.fallback_used is False
                    assert row.validation_passed is True
                    assert row.escalated is False
                    assert row.error_message is None
            finally:
                await gc.aclose()
                await oc.aclose()
                await engine.dispose()

    asyncio.run(_run())


def test_strict_timeouts_cancellation_and_metric_denominators() -> None:
    """Verify per-provider timeout, total budget, cancellation, and metric denominators."""

    async def _run() -> None:
        class SlowPrimary:
            name = "gemini"
            model_id = "gemini-3.1-flash-lite"

            async def complete(self, *, system: str, message: str, schema: dict):
                await asyncio.sleep(0.2)
                return None

        class FastFallback:
            name = "openrouter"
            model_id = "openrouter/free"

            async def complete(self, *, system: str, message: str, schema: dict):
                from app.llm.gateway import Completion

                return Completion(_classification_json(intent="order_tracking"), 10, 5)

        # Primary times out at 0.02s, fallback succeeds within 0.5s total budget
        d1 = await classify(
            "Na order ekkada undi?",
            SlowPrimary(),
            FastFallback(),
            timeout=0.02,
            fallback_timeout=0.2,
            total_timeout=0.5,
        )
        assert d1.reason == "classified"
        assert d1.provider == "openrouter"
        assert d1.fallback_used is True

        # Total budget exhausted after primary timeout -> time_budget_exceeded
        d2 = await classify(
            "Na order ekkada undi?",
            SlowPrimary(),
            SlowPrimary(),
            timeout=0.05,
            fallback_timeout=0.05,
            total_timeout=0.03,
        )
        assert d2.reason == "unavailable"
        assert d2.requires_review is True

        # Cancellation must propagate cleanly
        class CancelPrimary:
            name = "gemini"
            model_id = "gemini-3.1-flash-lite"

            async def complete(self, *, system: str, message: str, schema: dict):
                raise asyncio.CancelledError()

        cfg = Settings(_env_file=None, app_env="test", llm_enabled=True)
        with pytest.raises(asyncio.CancelledError):
            await classify_customer_message(
                "Where is my order?",
                settings=cfg,
                primary=CancelPrimary(),
                fallback=FastFallback(),
            )

    asyncio.run(_run())

    # Verify separated metric denominators across all 15 synthetic cases
    sample_results = []
    for case in SYNTHETIC_TEST_CASES:
        payload = _classification_json(
            intent=case.expected_intent or "other",
            human_requested=bool(case.expected_human_requested),
            refund_approval_requested=bool(case.expected_refund_approval_requested),
            uncertain=(case.expected_intent == "other"),
        )
        sample_results.append(
            _evaluate_case(case, "gemini", "gemini-3.1-flash-lite", payload, 80, 35, 500)
        )
    code, summary = summarize_live_results(sample_results, expected_total=15)
    assert code == 0
    m = summary["metrics"]
    assert m["intent_total"] == 12
    assert m["human_review_total"] == 15
    assert m["risk_flag_total"] == 3
    assert m["intent_accuracy"] == 1.0
    assert m["human_review_accuracy"] == 1.0
    assert m["risk_flag_accuracy"] == 1.0
    assert m["timeout_rate"] == 0.0
