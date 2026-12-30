"""Business policy and PostgreSQL endpoint tests."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from app.db.session import create_db_engine, create_session_factory
from app.main import create_app
from app.models import Order, OrderItem, Product, Refund
from app.services.policy import add_business_days, return_check
from fastapi.testclient import TestClient

from tests.test_rbac import rbac_fixture as rbac_fixture


@pytest.mark.parametrize(
    ("category", "days", "expected"),
    [
        ("electronics", 7, True),
        ("Books", 8, False),
        ("digital", 0, False),
        ("clothing", 14, True),
        ("footwear", 15, False),
        ("other", 14, True),
    ],
)
def test_window(category, days, expected):
    now = datetime(2026, 12, 25, tzinfo=UTC)
    result = return_check(category, True, "delivered", now - timedelta(days=days), False, now)
    assert result["eligible"] is expected


def test_review_and_eta():
    now = datetime(2026, 12, 4, tzinfo=UTC)
    assert return_check("digital", False, "delivered", now, True, now)["requires_human_review"]
    assert not return_check("books", True, "shipped", None, False, now)["eligible"]
    assert not return_check("books", False, "delivered", now, False, now)["eligible"]
    assert add_business_days(now, 5) == now + timedelta(days=7)
    assert add_business_days(now, 7) == now + timedelta(days=11)

    # Year-end / month-end business day check (Wed Dec 30 -> Wed Jan 6 / Fri Jan 8)
    year_end = datetime(2026, 12, 30, 10, 0, tzinfo=UTC)
    assert add_business_days(year_end, 5) == datetime(2027, 1, 6, 10, 0, tzinfo=UTC)
    assert add_business_days(year_end, 7) == datetime(2027, 1, 8, 10, 0, tzinfo=UTC)

    # Future, missing, and naive delivery timestamps
    future_res = return_check("electronics", True, "delivered", now + timedelta(days=1), False, now)
    assert not future_res["eligible"] and future_res["days_since_delivery"] is None
    missing_res = return_check("electronics", True, "delivered", None, False, now)
    assert not missing_res["eligible"] and missing_res["days_since_delivery"] is None
    naive_res = return_check("books", True, "delivered", datetime(2026, 12, 1), False, now)
    assert naive_res["days_since_delivery"] == 3 and naive_res["eligible"]


@pytest.fixture
def api(rbac_fixture):
    def auth(key):
        return {"Authorization": "Bearer " + rbac_fixture["tokens"][key]}

    with TestClient(
        create_app(settings=rbac_fixture["settings"]), base_url="http://testserver/api/v1/"
    ) as client:
        yield client, auth, rbac_fixture["resources"]


def test_commerce(api, rbac_fixture):
    c, auth, r = api

    async def insert_item():
        engine = create_db_engine(rbac_fixture["settings"])
        try:
            async with create_session_factory(engine).begin() as db:
                order = await db.get(Order, UUID(r["order_a"]))
                order.delivered_at = datetime.now(UTC) - timedelta(days=9)
                product = Product(
                    name="Phone",
                    category="other",
                    sku="phone",
                    price=10,
                    is_returnable=True,
                    stock_qty=2,
                )
                db.add(product)
                await db.flush()
                db.add(
                    OrderItem(
                        order_id=order.id,
                        product_id=product.id,
                        quantity=1,
                        unit_price=10,
                        category_snapshot="electronics",
                    )
                )
        finally:
            await engine.dispose()

    asyncio.run(insert_item())
    a, b = auth("cust_a"), auth("cust_b")
    path = "orders/" + r["order_a_number"]
    refund = "refunds/" + r["refund_a_number"]
    assert c.get("orders").status_code == 401
    assert c.get("orders", headers=auth("agent")).status_code == 403
    assert c.get("orders", headers=b).json()["items"] == []
    assert c.get("orders?page_size=0", headers=a).status_code == 422
    assert c.get("orders", headers=a).json()["items"][0]["order_number"] == r["order_a_number"]
    assert c.get(path, headers=b).status_code == 404
    assert c.get(refund, headers=b).status_code == 404
    assert c.get(refund, headers=a).json()["eta_from"] is None
    item = c.get(path, headers=a).json()["items"][0]["order_item_id"]
    data = dict(order_item_id=item, is_damaged=False)
    check = path + "/return-check"
    assert c.post(check, json=data, headers=b).status_code == 404
    result = c.post(check, json=data, headers=a).json()
    assert result["window_days"] == 7 and not result["eligible"]
    data["is_damaged"] = True
    assert c.post(check, json=data, headers=a).json()["requires_human_review"]
    data["order_item_id"] = str(uuid4())
    assert c.post(check, json=data, headers=a).status_code == 404
    # StrictBool rejects string "true"
    assert (
        c.post(
            check,
            json={"order_item_id": item, "is_damaged": "true"},
            headers=a,
        ).status_code
        == 422
    )

    # Approved refund ETA + Decimal serialization check
    async def approve_refund() -> None:
        engine = create_db_engine(rbac_fixture["settings"])
        try:
            async with create_session_factory(engine).begin() as db:
                ref = await db.get(Refund, UUID(r["refund_a"]))
                assert ref is not None
                ref.status = "approved"
                ref.approved_at = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
        finally:
            await engine.dispose()

    asyncio.run(approve_refund())
    ref_body = c.get(refund, headers=a).json()
    assert Decimal(str(ref_body["amount"])) == Decimal("49.99")
    assert ref_body["eta_from"].startswith("2027-01-06")
    assert ref_body["eta_to"].startswith("2027-01-08")


def test_ticket_lifecycle(api):
    c, auth, r = api
    a, b, agent = auth("cust_a"), auth("cust_b"), auth("agent")
    path = "tickets/" + r["ticket_a"]
    assert c.get("tickets", headers=b).json()["items"] == []
    assert c.get("tickets", headers=agent).json()["items"]
    assert c.get(path, headers=b).status_code == 404
    reply = path + "/replies"
    body = {"content": "Need help"}
    assert c.post(reply, json=body, headers=b).status_code == 404
    assert c.post(reply, json={"content": "  "}, headers=a).status_code == 422
    assert c.post(reply, json=body, headers=a).status_code == 201
    assert c.post(reply, json=body, headers=agent).status_code == 201
    resolve = path + "/resolve"
    note = {"resolution_note": "Replacement issued"}
    assert c.patch(resolve, json=note, headers=a).status_code == 403
    assert c.patch(resolve, json=note, headers=agent).json()["status"] == "resolved"
    assert c.patch(resolve, json=note, headers=auth("admin")).status_code == 409
    assert c.post(reply, json=body, headers=a).status_code == 409
    result = c.get(path, headers=a).json()
    assert result["resolved_at"] and result["replies"][-1]["content"] == "Replacement issued"


def test_per_user_rate_limit(api):
    c, auth, _ = api
    assert c.get("orders", headers=auth("cust_a")).status_code == 200
    c.app.state.business_limiter.max_requests = 1
    blocked = c.get("tickets", headers=auth("cust_a"))
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert c.get("tickets", headers=auth("cust_b")).status_code == 200


def test_openapi_schemas_and_ticket_validation_edges(api, rbac_fixture) -> None:
    """Verify explicit Pydantic OpenAPI schemas and ticket validation/concurrent edges."""
    c, auth, r = api
    a, agent = auth("cust_a"), auth("agent")

    openapi = c.app.openapi()
    schemas = openapi["components"]["schemas"]
    for schema_name in (
        "PaginatedOrdersResponse",
        "OrderDetailResponse",
        "ReturnCheckResponse",
        "RefundStatusResponse",
        "PaginatedTicketsResponse",
        "TicketDetailResponse",
        "TicketMessageResponse",
        "TicketSummaryResponse",
    ):
        assert schema_name in schemas

    # Invalid UUID and oversized content
    assert c.get("tickets/not-a-uuid", headers=a).status_code == 404
    path = "tickets/" + r["ticket_a"]
    assert c.post(path + "/replies", json={"content": "x" * 4001}, headers=a).status_code == 422
    assert (
        c.patch(path + "/resolve", json={"resolution_note": "   "}, headers=agent).status_code
        == 422
    )

    # Concurrent reply + resolve on a fresh ticket: one succeeds, other gets 409 or succeeds first
    async def _create_and_race() -> list[int]:
        from app.models import Ticket

        engine = create_db_engine(rbac_fixture["settings"])
        try:
            async with create_session_factory(engine).begin() as db:
                t = Ticket(
                    ticket_number=f"TKT-RACE-{uuid4().hex[:6]}",
                    conversation_id=UUID(r["conv_a"]),
                    user_id=rbac_fixture["cust_a"].id,
                    assigned_agent_id=rbac_fixture["agent"].id,
                    category="complaints",
                    escalation_reason="test",
                    ai_summary="Race test",
                    status="open",
                )
                db.add(t)
                await db.flush()
                tid = str(t.id)
        finally:
            await engine.dispose()

        app = create_app(settings=rbac_fixture["settings"])
        engine2 = create_db_engine(rbac_fixture["settings"])
        app.state.db_engine = engine2
        app.state.db_session_factory = create_session_factory(engine2)
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver/api/v1/"
            ) as ac:
                r1, r2 = await asyncio.gather(
                    ac.patch(
                        f"tickets/{tid}/resolve",
                        json={"resolution_note": "Resolved"},
                        headers=agent,
                    ),
                    ac.post(
                        f"tickets/{tid}/replies",
                        json={"content": "Follow up"},
                        headers=a,
                    ),
                )
                return [r1.status_code, r2.status_code]
        finally:
            await engine2.dispose()

    statuses = asyncio.run(_create_and_race())
    assert 200 in statuses
    assert set(statuses).issubset({200, 201, 409})
