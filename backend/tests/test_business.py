"""Business policy and PostgreSQL endpoint tests."""

import asyncio
import os
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import create_db_engine, create_session_factory
from app.main import create_app
from app.models import Conversation, Order, OrderItem, Product, Refund, Ticket, TicketMessage
from app.services.policy import add_business_days, return_check
from scripts.verify_business_apis import (
    EXPECTED_READ_ONLY_CHECKS,
    _assert_read_only_request,
    _validate_loopback_url,
)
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
    assert "missing or invalid" in future_res["reason"]
    missing_res = return_check("electronics", True, "delivered", None, False, now)
    assert not missing_res["eligible"] and missing_res["days_since_delivery"] is None
    naive_res = return_check("books", True, "delivered", datetime(2026, 12, 1), False, now)
    assert naive_res["days_since_delivery"] == 3 and naive_res["eligible"]
    assert "subject to standard product condition verification" in naive_res["reason"]


def test_return_check_status_specific_reasons():
    now = datetime(2026, 12, 25, tzinfo=UTC)
    cancelled = return_check("clothing", True, "cancelled", None, False, now)
    assert not cancelled["eligible"]
    assert cancelled["reason"] == "Order has been cancelled and cannot be returned."

    # Even if delivered_at is inconsistently populated on a cancelled order, status wins
    cancelled_with_date = return_check(
        "clothing", True, "cancelled", now - timedelta(days=2), False, now
    )
    assert not cancelled_with_date["eligible"]
    assert cancelled_with_date["days_since_delivery"] is None
    assert cancelled_with_date["reason"] == "Order has been cancelled and cannot be returned."

    processing = return_check("electronics", True, "processing", None, False, now)
    assert not processing["eligible"]
    assert processing["reason"] == "Order has not been delivered yet."

    pending = return_check("electronics", True, "pending", None, False, now)
    assert not pending["eligible"]
    assert pending["reason"] == "Order has not been delivered yet."

    shipped = return_check("books", True, "shipped", None, False, now)
    assert not shipped["eligible"]
    assert shipped["reason"] == "Order is in transit and cannot be returned yet."

    returned = return_check("clothing", True, "returned", now - timedelta(days=3), False, now)
    assert not returned["eligible"]
    assert returned["reason"] == "Order has already been returned."

    unknown = return_check("clothing", True, "on_hold", None, False, now)
    assert not unknown["eligible"]
    assert "on_hold" in unknown["reason"] and "cannot be returned" in unknown["reason"]


@pytest.fixture
def api(rbac_fixture):
    def auth(key):
        return {"Authorization": "Bearer " + rbac_fixture["tokens"][key]}

    with TestClient(
        create_app(settings=rbac_fixture["settings"]), base_url="http://testserver/api/v1/"
    ) as client:
        yield client, auth, rbac_fixture["resources"]


@pytest.mark.postgres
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


@pytest.mark.postgres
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


@pytest.mark.postgres
def test_per_user_rate_limit(api):
    c, auth, _ = api
    assert c.get("orders", headers=auth("cust_a")).status_code == 200
    c.app.state.business_limiter.max_requests = 1
    blocked = c.get("tickets", headers=auth("cust_a"))
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert c.get("tickets", headers=auth("cust_b")).status_code == 200


@pytest.mark.postgres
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


def test_verify_business_apis_safety_guards() -> None:
    """Verification script rejects external URLs and blocks ticket mutations."""
    assert EXPECTED_READ_ONLY_CHECKS == 30
    assert _validate_loopback_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000"
    assert _validate_loopback_url("http://localhost:8000") == "http://localhost:8000"
    for bad_url in (
        "https://api.example.com",
        "http://10.0.0.5:8000",
        "http://user:pass@127.0.0.1:8000",
        "ftp://127.0.0.1:8000",
    ):
        with pytest.raises(ValueError):
            _validate_loopback_url(bad_url)

    for method, path in (
        ("POST", "/api/v1/tickets/123/replies"),
        ("PATCH", "/api/v1/tickets/123/resolve"),
    ):
        with pytest.raises(RuntimeError):
            _assert_read_only_request(method, path)
    _assert_read_only_request("GET", "/api/v1/tickets/123")

    script_src = (
        Path(__file__).resolve().parent.parent / "scripts" / "verify_business_apis.py"
    ).read_text(encoding="utf-8")
    run_section = script_src.split("def run_verification", 1)[1]
    assert "/replies" not in run_section
    assert "/resolve" not in run_section


@pytest.mark.postgres
def test_live_server_positive_ticket_mutations_on_disposable_db(rbac_fixture) -> None:
    """Verify positive ticket replies, resolutions, and DB state against live Uvicorn."""
    settings = rbac_fixture["settings"]
    tok = rbac_fixture["tokens"]
    cust_hdr = {"Authorization": f"Bearer {tok['cust_a']}"}
    agent_hdr = {"Authorization": f"Bearer {tok['agent']}"}
    admin_hdr = {"Authorization": f"Bearer {tok['admin']}"}

    async def _seed_three_tickets() -> tuple[str, str, str]:
        engine = create_db_engine(settings)
        try:
            async with create_session_factory(engine).begin() as db:
                conv = Conversation(user_id=rbac_fixture["cust_a"].id, status="escalated")
                db.add(conv)
                await db.flush()
                tickets = [
                    Ticket(
                        ticket_number=f"TKT-LIVE-{i}-{uuid4().hex[:6]}",
                        conversation_id=conv.id,
                        user_id=rbac_fixture["cust_a"].id,
                        assigned_agent_id=rbac_fixture["agent"].id,
                        category="complaints",
                        escalation_reason="live test",
                        ai_summary="Live mutation test",
                        status="open",
                    )
                    for i in range(3)
                ]
                db.add_all(tickets)
                await db.flush()
                return str(tickets[0].id), str(tickets[1].id), str(tickets[2].id)
        finally:
            await engine.dispose()

    t1_id, t2_id, t3_id = asyncio.run(_seed_three_tickets())

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    backend_dir = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "test",
            "APP_DEBUG": "false",
            "DATABASE_URL": settings.database_url,
            "JWT_SECRET_KEY": settings.jwt_secret_key,
            "PYTHONPATH": str(backend_dir),
        }
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--app-dir",
            str(backend_dir),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        ready = False
        with httpx.Client(base_url=base_url, trust_env=False, follow_redirects=False) as probe:
            for _ in range(40):
                try:
                    if probe.get("/health/ready", timeout=1.0).status_code == 200:
                        ready = True
                        break
                except httpx.HTTPError:
                    time.sleep(0.25)
        assert ready, "Isolated Uvicorn test server failed to become ready"

        async def _verify_live_flow() -> None:
            engine = create_db_engine(settings)
            factory = create_session_factory(engine)
            try:
                async with httpx.AsyncClient(
                    base_url=base_url, trust_env=False, follow_redirects=False, timeout=10.0
                ) as client:
                    # 1. Customer reply
                    r1 = await client.post(
                        f"/api/v1/tickets/{t1_id}/replies",
                        json={"content": "Customer live reply"},
                        headers=cust_hdr,
                    )
                    assert r1.status_code == 201
                    async with factory() as db:
                        msgs = (
                            await db.scalars(
                                select(TicketMessage).where(TicketMessage.ticket_id == UUID(t1_id))
                            )
                        ).all()
                        assert [m.sender_role for m in msgs] == ["customer"]

                    # 2. Agent reply
                    r2 = await client.post(
                        f"/api/v1/tickets/{t1_id}/replies",
                        json={"content": "Agent live reply"},
                        headers=agent_hdr,
                    )
                    assert r2.status_code == 201
                    async with factory() as db:
                        cnt = await db.scalar(
                            select(func.count())
                            .select_from(TicketMessage)
                            .where(TicketMessage.ticket_id == UUID(t1_id))
                        )
                        assert cnt == 2

                    # 3. Admin reply
                    r3 = await client.post(
                        f"/api/v1/tickets/{t1_id}/replies",
                        json={"content": "Admin live reply"},
                        headers=admin_hdr,
                    )
                    assert r3.status_code == 201
                    async with factory() as db:
                        cnt = await db.scalar(
                            select(func.count())
                            .select_from(TicketMessage)
                            .where(TicketMessage.ticket_id == UUID(t1_id))
                        )
                        assert cnt == 3

                    # 3b. Customer cannot resolve ticket (403) and ticket stays open
                    r3b = await client.patch(
                        f"/api/v1/tickets/{t1_id}/resolve",
                        json={"resolution_note": "Customer cannot resolve"},
                        headers=cust_hdr,
                    )
                    assert r3b.status_code == 403
                    async with factory() as db:
                        t1_open = await db.get(Ticket, UUID(t1_id))
                        assert t1_open is not None and t1_open.status == "open"

                    # 4. Agent resolution + resolution_note persistence
                    r4 = await client.patch(
                        f"/api/v1/tickets/{t1_id}/resolve",
                        json={"resolution_note": "Agent resolved via live HTTP"},
                        headers=agent_hdr,
                    )
                    assert r4.status_code == 200
                    async with factory() as db:
                        t1 = await db.get(Ticket, UUID(t1_id))
                        assert t1 is not None and t1.status == "resolved"
                        assert t1.resolved_at is not None
                        notes = (
                            await db.scalars(
                                select(TicketMessage).where(TicketMessage.ticket_id == UUID(t1_id))
                            )
                        ).all()
                        assert any(
                            m.content == "Agent resolved via live HTTP"
                            and m.sender_id == rbac_fixture["agent"].id
                            and m.sender_role == "agent"
                            for m in notes
                        )

                    # 5. Duplicate resolution rejection (409) & DB unchanged
                    r5 = await client.patch(
                        f"/api/v1/tickets/{t1_id}/resolve",
                        json={"resolution_note": "Duplicate"},
                        headers=admin_hdr,
                    )
                    assert r5.status_code == 409

                    # 6. Reply after resolution rejection (409) & DB unchanged
                    r6 = await client.post(
                        f"/api/v1/tickets/{t1_id}/replies",
                        json={"content": "After close"},
                        headers=cust_hdr,
                    )
                    assert r6.status_code == 409
                    async with factory() as db:
                        cnt = await db.scalar(
                            select(func.count())
                            .select_from(TicketMessage)
                            .where(TicketMessage.ticket_id == UUID(t1_id))
                        )
                        assert cnt == 4

                    # 7. Admin resolution on second ticket
                    r7 = await client.patch(
                        f"/api/v1/tickets/{t2_id}/resolve",
                        json={"resolution_note": "Admin resolved via live HTTP"},
                        headers=admin_hdr,
                    )
                    assert r7.status_code == 200
                    async with factory() as db:
                        t2 = await db.get(Ticket, UUID(t2_id))
                        assert t2 is not None and t2.status == "resolved"
                        assert t2.resolved_at is not None
                        notes2 = (
                            await db.scalars(
                                select(TicketMessage).where(TicketMessage.ticket_id == UUID(t2_id))
                            )
                        ).all()
                        assert any(
                            m.content == "Admin resolved via live HTTP"
                            and m.sender_id == rbac_fixture["admin"].id
                            and m.sender_role == "admin"
                            for m in notes2
                        )

                    # 8. Concurrent reply and resolution on third ticket
                    c_rep, c_res = await asyncio.gather(
                        client.post(
                            f"/api/v1/tickets/{t3_id}/replies",
                            json={"content": "Concurrent live reply"},
                            headers=cust_hdr,
                        ),
                        client.patch(
                            f"/api/v1/tickets/{t3_id}/resolve",
                            json={"resolution_note": "Concurrent live resolve"},
                            headers=agent_hdr,
                        ),
                    )
                    assert c_res.status_code == 200
                    assert c_rep.status_code in {201, 409}
                    async with factory() as db:
                        t3 = await db.get(Ticket, UUID(t3_id))
                        assert t3 is not None and t3.status == "resolved"
            finally:
                await engine.dispose()

        asyncio.run(_verify_live_flow())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        if proc.stderr is not None:
            proc.stderr.close()
