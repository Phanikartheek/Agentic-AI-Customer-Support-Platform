"""PostgreSQL integration tests for Module 5-7: Agent, Conversation Memory, and Escalation."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db.session import create_db_engine, create_session_factory
from app.main import create_app
from app.models import Order, OrderItem, Product, Refund
from tests.test_rbac import rbac_fixture as rbac_fixture

pytestmark = pytest.mark.postgres


def test_end_to_end_agent_memory_and_escalation_postgres(rbac_fixture) -> None:
    """Verify RAG chat, multi-turn order/return/refund tools, feedback, and escalation in DB."""
    settings = rbac_fixture["settings"].model_copy(
        update={"llm_enabled": False, "rag_min_relevance_score": 0.15}
    )
    tok = rbac_fixture["tokens"]
    cust_a = {"Authorization": f"Bearer {tok['cust_a']}"}
    cust_b = {"Authorization": f"Bearer {tok['cust_b']}"}
    agent = {"Authorization": f"Bearer {tok['agent']}"}
    admin = {"Authorization": f"Bearer {tok['admin']}"}

    async def _seed_commerce() -> None:
        engine = create_db_engine(settings)
        now = datetime.now(UTC)
        try:
            async with create_session_factory(engine).begin() as db:
                prod = Product(
                    sku=f"SKU-PG-{uuid4().hex[:6]}",
                    name="Wireless Headphones",
                    category="electronics",
                    price=Decimal("2499.00"),
                    stock_qty=10,
                    is_returnable=True,
                )
                db.add(prod)
                await db.flush()
                order = Order(
                    order_number="ORD-PG-001",
                    user_id=rbac_fixture["cust_a"].id,
                    status="delivered",
                    carrier="BlueDart",
                    tracking_number="BD-PG-12345",
                    estimated_delivery_at=now - timedelta(days=3),
                    delivered_at=now - timedelta(days=2),
                    total_amount=Decimal("2499.00"),
                )
                db.add(order)
                await db.flush()
                db.add(
                    OrderItem(
                        order_id=order.id,
                        product_id=prod.id,
                        category_snapshot=prod.category,
                        quantity=1,
                        unit_price=Decimal("2499.00"),
                    )
                )
                db.add(
                    Refund(
                        refund_number="REF-PG-001",
                        order_id=order.id,
                        user_id=rbac_fixture["cust_a"].id,
                        amount=Decimal("2499.00"),
                        status="approved",
                        reason="Damaged packaging",
                        approved_by_agent_id=rbac_fixture["agent"].id,
                        approved_at=now - timedelta(days=1),
                    )
                )
        finally:
            await engine.dispose()

    asyncio.run(_seed_commerce())

    with TestClient(create_app(settings)) as client:
        # 1. Admin ingests ShopEase Return Policy
        ingest = client.post(
            "/api/v1/knowledge/documents",
            json={
                "title": "ShopEase Return Policy",
                "doc_type": "return_policy",
                "content": (
                    "Electronics items have a 7-day return window from delivery. "
                    "Damaged items require human review."
                ),
            },
            headers=admin,
        )
        assert ingest.status_code == 201, ingest.text

        # 2. Customer A creates conversation & lists it
        conv_resp = client.post("/api/v1/conversations", headers=cust_a)
        assert conv_resp.status_code == 201
        conv_id = conv_resp.json()["id"]
        assert any(
            item["id"] == conv_id
            for item in client.get("/api/v1/conversations", headers=cust_a).json()["items"]
        )

        # 3. Turn 1: RAG policy question with citations
        t1 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={
                "content": "What is the return window for electronics?",
                "client_message_uuid": str(uuid4()),
            },
            headers=cust_a,
        )
        assert t1.status_code == 200, t1.text
        d1 = t1.json()
        assert d1["escalated"] is False
        assert len(d1["citations"]) >= 1
        assert "7-day" in d1["assistant_message"]["content"]
        assistant_msg_id = d1["assistant_message"]["id"]

        # 4. Turn 2 & 3: Order tracking
        t2 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Where is my order?"},
            headers=cust_a,
        )
        assert t2.status_code == 200
        assert "order number" in t2.json()["assistant_message"]["content"].lower()

        t3_uuid = str(uuid4())
        t3 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "ORD-PG-001", "client_message_uuid": t3_uuid},
            headers=cust_a,
        )
        assert t3.status_code == 200
        assert "BlueDart" in t3.json()["assistant_message"]["content"]
        assert "BD-PG-12345" in t3.json()["assistant_message"]["content"]

        # Duplicate client_message_uuid rejected with 409
        assert (
            client.post(
                f"/api/v1/conversations/{conv_id}/messages",
                json={"content": "ORD-PG-001", "client_message_uuid": t3_uuid},
                headers=cust_a,
            ).status_code
            == 409
        )

        # 5. Turn 4: Contextual follow-up ("Can I return it?") resolves ORD-PG-001 from history
        t4 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Can I return it?"},
            headers=cust_a,
        )
        assert t4.status_code == 200
        assert "Eligible" in t4.json()["assistant_message"]["content"]

        # 6. Turn 5: Refund lookup
        t5 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Check refund REF-PG-001"},
            headers=cust_a,
        )
        assert t5.status_code == 200
        assert "2499.00" in t5.json()["assistant_message"]["content"]
        assert "approved" in t5.json()["assistant_message"]["content"]

        # 7. Cross-customer isolation (404) & Feedback (-1/1 valid, 5 -> 422, duplicate -> 409)
        assert client.get(f"/api/v1/conversations/{conv_id}", headers=cust_b).status_code == 404
        assert (
            client.post(
                f"/api/v1/messages/{assistant_msg_id}/feedback",
                json={"rating": 1},
                headers=cust_b,
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/messages/{assistant_msg_id}/feedback",
                json={"rating": 5},
                headers=cust_a,
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/api/v1/messages/{assistant_msg_id}/feedback",
                json={"rating": 1, "comment": "Helpful"},
                headers=cust_a,
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/v1/messages/{assistant_msg_id}/feedback",
                json={"rating": -1},
                headers=cust_a,
            ).status_code
            == 409
        )

        # 8. Turn 6 & 7: Escalation + duplicate ticket prevention
        t6 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "My product arrived damaged."},
            headers=cust_a,
        )
        assert t6.status_code == 200
        d6 = t6.json()
        assert d6["escalated"] is True
        ticket_id = d6["ticket_id"]
        assert ticket_id is not None

        t7 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Connect me to a human agent."},
            headers=cust_a,
        )
        assert t7.status_code == 200
        assert t7.json()["ticket_id"] == ticket_id

        # 9. Agent reviews escalated ticket, replies, resolves, and Customer A sees update
        tkt_detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=agent)
        assert tkt_detail.status_code == 200
        assert tkt_detail.json()["ai_summary"].startswith("[AI-Generated Summary")

        assert (
            client.post(
                f"/api/v1/tickets/{ticket_id}/replies",
                json={"content": "We are shipping a replacement."},
                headers=agent,
            ).status_code
            == 201
        )
        assert (
            client.patch(
                f"/api/v1/tickets/{ticket_id}/resolve",
                json={"resolution_note": "Replacement confirmed."},
                headers=agent,
            ).status_code
            == 200
        )

        cust_view = client.get(f"/api/v1/tickets/{ticket_id}", headers=cust_a).json()
        assert cust_view["status"] == "resolved"
        assert any(m["content"] == "Replacement confirmed." for m in cust_view["replies"])


def test_general_policy_vs_order_context_routing_postgres(rbac_fixture) -> None:
    """Verify all 7 policy vs order-context routing scenarios against live PostgreSQL + RAG."""
    settings = rbac_fixture["settings"].model_copy(
        update={"llm_enabled": False, "rag_min_relevance_score": 0.15}
    )
    tok = rbac_fixture["tokens"]
    cust_a = {"Authorization": f"Bearer {tok['cust_a']}"}
    admin = {"Authorization": f"Bearer {tok['admin']}"}

    app = create_app(settings=settings)
    with TestClient(app) as client:
        # Ensure KB has general return policy doc alongside existing electronics doc
        assert (
            client.post(
                "/api/v1/knowledge/documents",
                json={
                    "title": "ShopEase General Return Policy Overview",
                    "doc_type": "return_policy",
                    "content": (
                        "ShopEase general return policy: default return window is 14 days "
                        "from delivery. Electronics have a 7-day return window."
                    ),
                },
                headers=admin,
            ).status_code
            == 201
        )

        # Fresh conversation: scenarios 1, 2, 3
        c_fresh = client.post("/api/v1/conversations", headers=cust_a).json()["id"]
        for q in (
            "What is your return policy?",
            "Explain the general return policy of ShopEase.",
            "What is the return window for electronics?",
        ):
            r = client.post(
                f"/api/v1/conversations/{c_fresh}/messages",
                json={"content": q},
                headers=cust_a,
            )
            assert r.status_code == 200
            msg = r.json()["assistant_message"]
            assert msg["citations"], f"Expected RAG citations for: {q}"
            assert "ORD-" not in msg["content"]

        # Conversation with prior order ORD-PG-001: scenarios 4, 5, 6
        c_ord = client.post("/api/v1/conversations", headers=cust_a).json()["id"]
        r_ord = client.post(
            f"/api/v1/conversations/{c_ord}/messages",
            json={"content": "Can I return order ORD-PG-001?"},
            headers=cust_a,
        )
        assert r_ord.status_code == 200
        assert "ORD-PG-001" in r_ord.json()["assistant_message"]["content"]

        r_anaphora = client.post(
            f"/api/v1/conversations/{c_ord}/messages",
            json={"content": "Can I return it?"},
            headers=cust_a,
        )
        assert r_anaphora.status_code == 200
        assert "ORD-PG-001" in r_anaphora.json()["assistant_message"]["content"]

        r_general_after_order = client.post(
            f"/api/v1/conversations/{c_ord}/messages",
            json={"content": "What is your return policy?"},
            headers=cust_a,
        )
        assert r_general_after_order.status_code == 200
        gen_msg = r_general_after_order.json()["assistant_message"]
        assert gen_msg["citations"]
        assert "ORD-PG-001" not in gen_msg["content"]

        # Scenario 7: Missing KB information -> honest escalation without fabrication
        r_missing = client.post(
            f"/api/v1/conversations/{c_fresh}/messages",
            json={"content": "What is the recipe for chocolate cake?"},
            headers=cust_a,
        )
        assert r_missing.status_code == 200
        assert r_missing.json()["escalated"] is True
        assert "do not have enough verified information" in (
            r_missing.json()["assistant_message"]["content"].lower()
        )


def test_feedback_persistence_duplicate_ownership_and_analytics_postgres(rbac_fixture) -> None:
    """Verify +1/-1 feedback persistence, 409 duplicate guard, 404 ownership, and analytics."""
    settings = rbac_fixture["settings"].model_copy(
        update={"llm_enabled": False, "rag_min_relevance_score": 0.15}
    )
    tok = rbac_fixture["tokens"]
    cust_a = {"Authorization": f"Bearer {tok['cust_a']}"}
    cust_b = {"Authorization": f"Bearer {tok['cust_b']}"}
    admin = {"Authorization": f"Bearer {tok['admin']}"}

    app = create_app(settings=settings)
    with TestClient(app) as client:
        before = client.get("/api/v1/admin/analytics", headers=admin).json()

        conv_id = client.post("/api/v1/conversations", headers=cust_a).json()["id"]
        t1 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "What is your return policy?"},
            headers=cust_a,
        ).json()
        t2 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Where is my order ORD-PG-001?"},
            headers=cust_a,
        ).json()

        user_msg_id = t1["user_message"]["id"]
        asst_1_id = t1["assistant_message"]["id"]
        asst_2_id = t2["assistant_message"]["id"]

        # Customer message cannot be rated
        assert (
            client.post(
                f"/api/v1/messages/{user_msg_id}/feedback",
                json={"rating": 1},
                headers=cust_a,
            ).status_code
            == 400
        )

        # Cross-customer ownership rejected (404)
        assert (
            client.post(
                f"/api/v1/messages/{asst_1_id}/feedback",
                json={"rating": 1},
                headers=cust_b,
            ).status_code
            == 404
        )

        # Valid +1 and -1 submissions succeed (201)
        assert (
            client.post(
                f"/api/v1/messages/{asst_1_id}/feedback",
                json={"rating": 1},
                headers=cust_a,
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/v1/messages/{asst_2_id}/feedback",
                json={"rating": -1},
                headers=cust_a,
            ).status_code
            == 201
        )

        # Duplicate feedback rejected with 409 Conflict
        assert (
            client.post(
                f"/api/v1/messages/{asst_1_id}/feedback",
                json={"rating": -1},
                headers=cust_a,
            ).status_code
            == 409
        )

        # Conversation detail persists feedback_rating across reload/re-login
        detail = client.get(f"/api/v1/conversations/{conv_id}", headers=cust_a)
        assert detail.status_code == 200
        by_id = {m["id"]: m["feedback_rating"] for m in detail.json()["messages"]}
        assert by_id[asst_1_id] == 1
        assert by_id[asst_2_id] == -1
        assert by_id[user_msg_id] is None

        # Admin analytics reflects the two new feedback records
        after = client.get("/api/v1/admin/analytics", headers=admin).json()
        assert after["feedback_count"] == before["feedback_count"] + 2
        assert after["avg_feedback_rating"] is not None
