"""Tests for Module 9 Prometheus metrics and Admin analytics PostgreSQL integration."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.db.session import create_db_engine, create_session_factory, get_db
from app.main import create_app
from app.models import AIExecutionLog, Conversation, Feedback, Message, Ticket, User
from app.services.authorization_service import ensure_reference_roles
from tests.test_database import _get_admin_db_url, _run_alembic, disposable_database


def test_prometheus_metrics_endpoint_exposes_http_counters() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        jwt_secret_key="test-secret-key-for-metrics-auth-verification",
        metrics_scrape_token="test-scrape-token-12345",
    )
    app = create_app(settings=settings)
    admin_tok, _ = create_access_token(subject=str(uuid4()), role="admin", settings=settings)
    cust_tok, _ = create_access_token(subject=str(uuid4()), role="customer", settings=settings)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        # Unauthenticated & invalid bearer token -> 401
        assert client.get("/metrics").status_code == 401
        assert (
            client.get("/metrics", headers={"Authorization": "Bearer wrong-token"}).status_code
            == 401
        )
        # Customer JWT -> 403
        assert (
            client.get("/metrics", headers={"Authorization": f"Bearer {cust_tok}"}).status_code
            == 403
        )
        # Valid scrape token -> 200
        metrics_resp = client.get(
            "/metrics", headers={"Authorization": "Bearer test-scrape-token-12345"}
        )
        assert metrics_resp.status_code == 200
        assert "supportiq_http_requests_total" in metrics_resp.text
        assert "supportiq_http_request_duration_seconds_sum" in metrics_resp.text
        # Valid admin JWT -> 200
        assert (
            client.get("/metrics", headers={"Authorization": f"Bearer {admin_tok}"}).status_code
            == 200
        )


def test_admin_endpoints_require_authentication() -> None:
    async def _dummy_db():
        yield None

    app = create_app(settings=Settings(_env_file=None, app_env="test"))
    app.dependency_overrides[get_db] = _dummy_db
    with TestClient(app) as client:
        assert client.get("/api/v1/admin/analytics").status_code == 401
        assert client.get("/api/v1/admin/users").status_code == 401
        assert client.get("/api/v1/admin/ai-logs").status_code == 401


@pytest.mark.postgres
def test_admin_analytics_empty_db_seeded_counts_rbac_and_metrics_postgres() -> None:
    async def _run() -> None:
        async with disposable_database(_get_admin_db_url()) as (_, db_url):
            await asyncio.to_thread(_run_alembic, db_url, "upgrade", "head")
            settings = Settings(
                _env_file=None,
                app_env="test",
                database_url=db_url,
                jwt_secret_key="test-secret-key-for-admin-analytics-integration",
            )
            engine = create_db_engine(settings)
            try:
                async with create_session_factory(engine).begin() as db:
                    roles = await ensure_reference_roles(db)
                    pw_hash = await asyncio.to_thread(hash_password, "SupportIQ!Pass123")
                    cust = User(
                        email=f"cust-{uuid4().hex[:6]}@example.com",
                        password_hash=pw_hash,
                        full_name="Analytics Customer",
                        role_id=roles["customer"].id,
                        is_active=True,
                    )
                    agent = User(
                        email=f"agent-{uuid4().hex[:6]}@example.com",
                        password_hash=pw_hash,
                        full_name="Analytics Agent",
                        role_id=roles["agent"].id,
                        is_active=True,
                    )
                    admin = User(
                        email=f"admin-{uuid4().hex[:6]}@example.com",
                        password_hash=pw_hash,
                        full_name="Analytics Admin",
                        role_id=roles["admin"].id,
                        is_active=True,
                    )
                    db.add_all([cust, agent, admin])
                    await db.flush()
                    cust_id = cust.id
                    cust_email = cust.email
                    cust_tok, _ = create_access_token(
                        subject=str(cust.id), role="customer", settings=settings
                    )
                    agent_tok, _ = create_access_token(
                        subject=str(agent.id), role="agent", settings=settings
                    )
                    admin_tok, _ = create_access_token(
                        subject=str(admin.id), role="admin", settings=settings
                    )
            finally:
                await engine.dispose()

            cust_hdr = {"Authorization": f"Bearer {cust_tok}"}
            agent_hdr = {"Authorization": f"Bearer {agent_tok}"}
            admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

            app = create_app(settings=settings)
            async with (
                app.router.lifespan_context(app),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://testserver",
                ) as client,
            ):
                # Non-admin roles rejected on all admin endpoints
                for hdr in (cust_hdr, agent_hdr):
                    assert (
                        await client.get("/api/v1/admin/analytics", headers=hdr)
                    ).status_code == 403
                    assert (await client.get("/api/v1/admin/users", headers=hdr)).status_code == 403
                    assert (
                        await client.get("/api/v1/admin/ai-logs", headers=hdr)
                    ).status_code == 403

                # Empty dataset boundary: zero counts and None rates
                empty_resp = await client.get("/api/v1/admin/analytics", headers=admin_hdr)
                assert empty_resp.status_code == 200
                empty_data = empty_resp.json()
                assert empty_data["total_conversations"] == 0
                assert empty_data["escalated_conversations"] == 0
                assert empty_data["escalation_rate"] is None
                assert empty_data["avg_feedback_rating"] is None
                assert empty_data["avg_ai_latency_ms"] is None
                assert empty_data["ai_failure_rate"] is None
                assert empty_data["fallback_rate"] is None
                assert empty_data["providers"] == []

                # Seed known records directly into isolated disposable PostgreSQL database
                seed_engine = create_db_engine(settings)
                now = datetime.now(UTC)
                try:
                    async with create_session_factory(seed_engine).begin() as db:
                        c1 = Conversation(
                            user_id=cust_id,
                            status="active",
                            started_at=now,
                            last_message_at=now,
                        )
                        c2 = Conversation(
                            user_id=cust_id,
                            status="escalated",
                            started_at=now,
                            last_message_at=now,
                        )
                        db.add_all([c1, c2])
                        await db.flush()

                        m1 = Message(
                            conversation_id=c1.id,
                            sender_type="customer",
                            content="Where is my order?",
                        )
                        m2 = Message(
                            conversation_id=c1.id,
                            sender_type="assistant",
                            content="Checking order.",
                        )
                        m3 = Message(
                            conversation_id=c2.id,
                            sender_type="customer",
                            content="Damaged item",
                        )
                        m4 = Message(
                            conversation_id=c2.id,
                            sender_type="assistant",
                            content="Escalating your damaged item.",
                        )
                        db.add_all([m1, m2, m3, m4])
                        await db.flush()

                        t1 = Ticket(
                            ticket_number=f"TKT-{uuid4().hex[:8].upper()}",
                            conversation_id=c2.id,
                            user_id=cust_id,
                            category="complaint_or_damage",
                            escalation_reason="Damaged item reported.",
                            status="open",
                            priority="high",
                            ai_summary="Damaged item reported.",
                        )
                        t2 = Ticket(
                            ticket_number=f"TKT-{uuid4().hex[:8].upper()}",
                            conversation_id=c1.id,
                            user_id=cust_id,
                            category="order_tracking",
                            escalation_reason="Customer requested follow-up.",
                            status="resolved",
                            priority="medium",
                            ai_summary="Resolved tracking query.",
                            resolved_at=now,
                        )
                        db.add_all([t1, t2])
                        await db.flush()

                        db.add_all(
                            [
                                Feedback(
                                    user_id=cust_id,
                                    message_id=m2.id,
                                    rating=1,
                                ),
                                Feedback(
                                    user_id=cust_id,
                                    message_id=m4.id,
                                    rating=-1,
                                ),
                            ]
                        )

                        db.add_all(
                            [
                                AIExecutionLog(
                                    conversation_id=c1.id,
                                    prompt_version="v1",
                                    provider="gemini",
                                    model_id="gemini-3.1-flash-lite-preview",
                                    intent="order_tracking",
                                    input_tokens=100,
                                    output_tokens=20,
                                    latency_ms=100,
                                    fallback_used=False,
                                    validation_passed=True,
                                    escalated=False,
                                ),
                                AIExecutionLog(
                                    conversation_id=c2.id,
                                    prompt_version="v1",
                                    provider="openrouter",
                                    model_id="openrouter/free",
                                    intent="complaint_or_damage",
                                    input_tokens=50,
                                    output_tokens=10,
                                    latency_ms=300,
                                    fallback_used=True,
                                    validation_passed=False,
                                    escalated=True,
                                ),
                            ]
                        )
                finally:
                    await seed_engine.dispose()

                seeded_resp = await client.get("/api/v1/admin/analytics", headers=admin_hdr)
                assert seeded_resp.status_code == 200
                data = seeded_resp.json()
                assert data["total_conversations"] == 2
                assert data["escalated_conversations"] == 1
                assert data["escalation_rate"] == 0.5
                assert data["total_customer_messages"] == 2
                assert data["open_tickets"] == 1
                assert data["resolved_tickets"] == 1
                assert data["feedback_count"] == 2
                assert data["avg_feedback_rating"] == 0.0
                assert data["total_ai_executions"] == 2
                assert data["avg_ai_latency_ms"] == 200.0
                assert data["ai_failure_rate"] == 0.5
                assert data["fallback_rate"] == 0.5
                assert data["total_input_tokens"] == 150
                assert data["total_output_tokens"] == 30
                providers = {p["provider"]: p for p in data["providers"]}
                assert providers["gemini"] == {
                    "provider": "gemini",
                    "count": 1,
                    "avg_latency_ms": 100.0,
                }
                assert providers["openrouter"] == {
                    "provider": "openrouter",
                    "count": 1,
                    "avg_latency_ms": 300.0,
                }

                # Verify /metrics requires auth and does not leak secrets or customer emails
                assert (await client.get("/metrics")).status_code == 401
                metrics_resp = await client.get("/metrics", headers=admin_hdr)
                assert metrics_resp.status_code == 200
                metrics_text = metrics_resp.text
                assert admin_tok not in metrics_text
                assert cust_tok not in metrics_text
                assert cust_email not in metrics_text

    asyncio.run(_run())
