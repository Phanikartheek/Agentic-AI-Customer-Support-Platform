"""Automated tests for centralized RBAC, resource ownership, and audit logging."""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal
from typing import Annotated

import pytest
import pytest_asyncio
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.permissions import Permission, RoleName, has_permission, has_role
from app.core.security import create_access_token, hash_password
from app.db.session import create_db_engine, create_session_factory
from app.dependencies.authorization import (
    require_admin,
    require_agent_or_admin,
    require_customer,
    require_customer_resource_owner,
    require_order_owner_by_number,
    require_owner_or_allowed_roles,
    require_permissions,
    require_refund_owner_by_number,
    require_resource_owner,
    require_roles,
)
from app.main import create_app
from app.models.audit import AuditLog
from app.models.commerce import Order, Refund
from app.models.conversation import Conversation, Feedback, Message, Ticket, TicketMessage
from app.models.user import Role, User
from app.services.authorization_service import OwnedResourceType, ensure_reference_roles
from tests.test_database import _get_admin_db_url, _run_alembic, disposable_database

pytestmark = pytest.mark.postgres


def _build_rbac_test_app(settings: Settings):
    """Attach test-only RBAC/ownership routes on an isolated test app instance."""
    app = create_app(settings=settings)

    @app.get("/_test/customer-only")
    async def customer_only(user: Annotated[User, Depends(require_customer)]) -> dict:
        return {"user_id": str(user.id), "role": user.role.name}

    @app.get("/_test/agent-or-admin")
    async def agent_or_admin(user: Annotated[User, Depends(require_agent_or_admin)]) -> dict:
        return {"user_id": str(user.id), "role": user.role.name}

    @app.post("/_test/tickets/resolve")
    async def resolve_ticket_perm(
        user: Annotated[User, Depends(require_permissions(Permission.TICKET_RESOLVE))],
    ) -> dict:
        return {"resolved_by": str(user.id)}

    @app.post("/_test/kb/manage")
    async def kb_manage(
        user: Annotated[User, Depends(require_permissions(Permission.KB_MANAGE))],
    ) -> dict:
        return {"managed_by": str(user.id)}

    @app.post("/_test/eval/run")
    async def eval_run(
        user: Annotated[User, Depends(require_admin)],
        _: Annotated[User, Depends(require_permissions(Permission.EVAL_RUN))],
    ) -> dict:
        return {"executed_by": str(user.id)}

    @app.get("/_test/orders/{resource_id}")
    async def read_order(
        order: Annotated[Order, Depends(require_resource_owner(OwnedResourceType.ORDER))],
    ) -> dict:
        return {"order_id": str(order.id)}

    @app.get("/_test/refunds/{resource_id}")
    async def read_refund(
        refund: Annotated[Refund, Depends(require_resource_owner(OwnedResourceType.REFUND))],
    ) -> dict:
        return {"refund_id": str(refund.id)}

    @app.get("/_test/conversations/{resource_id}")
    async def read_conversation(
        conv: Annotated[
            Conversation,
            Depends(require_resource_owner(OwnedResourceType.CONVERSATION)),
        ],
    ) -> dict:
        return {"conversation_id": str(conv.id)}

    @app.get("/_test/messages/{resource_id}")
    async def read_message(
        msg: Annotated[Message, Depends(require_resource_owner(OwnedResourceType.MESSAGE))],
    ) -> dict:
        return {"message_id": str(msg.id)}

    @app.get("/_test/feedback/{resource_id}")
    async def read_feedback(
        fb: Annotated[Feedback, Depends(require_resource_owner(OwnedResourceType.FEEDBACK))],
    ) -> dict:
        return {"feedback_id": str(fb.id)}

    @app.get("/_test/tickets/{resource_id}")
    async def read_ticket(
        ticket: Annotated[
            Ticket,
            Depends(
                require_owner_or_allowed_roles(
                    OwnedResourceType.TICKET,
                    allowed_roles=(RoleName.AGENT, RoleName.ADMIN),
                )
            ),
        ],
    ) -> dict:
        return {"ticket_id": str(ticket.id)}

    @app.get("/_test/ticket-messages/{resource_id}")
    async def read_ticket_message(
        t_msg: Annotated[
            TicketMessage,
            Depends(
                require_owner_or_allowed_roles(
                    OwnedResourceType.TICKET_MESSAGE,
                    allowed_roles=(RoleName.AGENT, RoleName.ADMIN),
                )
            ),
        ],
    ) -> dict:
        return {"ticket_message_id": str(t_msg.id)}

    @app.get("/_test/unknown-role-check")
    async def unknown_role_route(
        user: Annotated[User, Depends(require_roles(RoleName.CUSTOMER))],
    ) -> dict:
        return {"ok": str(user.id)}

    @app.get("/_test/strict-customer-orders/{resource_id}")
    async def strict_customer_order(
        order: Annotated[Order, Depends(require_customer_resource_owner(OwnedResourceType.ORDER))],
    ) -> dict:
        return {"order_id": str(order.id)}

    @app.get("/_test/by-number/orders/{order_number}")
    async def order_by_number(
        order: Annotated[Order, Depends(require_order_owner_by_number())],
    ) -> dict:
        return {"order_number": order.order_number}

    @app.get("/_test/by-number/refunds/{refund_number}")
    async def refund_by_number(
        refund: Annotated[Refund, Depends(require_refund_owner_by_number())],
    ) -> dict:
        return {"refund_number": refund.refund_number}

    return app


@pytest_asyncio.fixture(scope="module")
async def rbac_fixture() -> AsyncGenerator[dict]:
    """Provision an isolated disposable DB with Customer A, B, Agent, Admin, Inactive, and data."""
    admin_dsn = _get_admin_db_url()
    async with disposable_database(admin_dsn) as (_, db_url):
        await asyncio.to_thread(_run_alembic, db_url, "upgrade", "head")
        settings = Settings(
            _env_file=None,
            app_env="test",
            app_debug=False,
            database_url=db_url,
            jwt_secret_key="synthetic-rbac-test-secret-key-at-least-32-chars",
            jwt_algorithm="HS256",
            jwt_access_token_expire_minutes=60,
        )

        engine = create_db_engine(settings)
        factory = create_session_factory(engine)
        try:
            async with factory() as session:
                roles = await ensure_reference_roles(session)
                # Verify idempotent second call creates no duplicates
                roles_again = await ensure_reference_roles(session)
                assert set(roles.keys()) == {"customer", "agent", "admin"}
                assert set(roles_again.keys()) == {"customer", "agent", "admin"}

                pw_hash = hash_password("SyntheticPass123")
                cust_a = User(
                    role_id=roles["customer"].id,
                    email="cust_a@shopease.synthetic",
                    password_hash=pw_hash,
                    full_name="Customer A",
                    is_active=True,
                )
                cust_b = User(
                    role_id=roles["customer"].id,
                    email="cust_b@shopease.synthetic",
                    password_hash=pw_hash,
                    full_name="Customer B",
                    is_active=True,
                )
                agent = User(
                    role_id=roles["agent"].id,
                    email="agent@shopease.synthetic",
                    password_hash=pw_hash,
                    full_name="Support Agent",
                    is_active=True,
                )
                admin = User(
                    role_id=roles["admin"].id,
                    email="admin@shopease.synthetic",
                    password_hash=pw_hash,
                    full_name="Platform Admin",
                    is_active=True,
                )
                inactive = User(
                    role_id=roles["customer"].id,
                    email="inactive@shopease.synthetic",
                    password_hash=pw_hash,
                    full_name="Inactive Customer",
                    is_active=False,
                )
                session.add_all([cust_a, cust_b, agent, admin, inactive])
                await session.flush()

                order_a = Order(
                    order_number=f"ORD-A-{uuid.uuid4().hex[:6]}",
                    user_id=cust_a.id,
                    status="delivered",
                    total_amount=Decimal("49.99"),
                )
                conv_a = Conversation(user_id=cust_a.id, status="escalated")
                session.add_all([order_a, conv_a])
                await session.flush()

                refund_a = Refund(
                    refund_number=f"REF-A-{uuid.uuid4().hex[:6]}",
                    order_id=order_a.id,
                    user_id=cust_a.id,
                    amount=Decimal("49.99"),
                    status="requested",
                )
                msg_a = Message(
                    conversation_id=conv_a.id,
                    sender_type="customer",
                    content="Order arrived damaged.",
                )
                ticket_a = Ticket(
                    ticket_number=f"TKT-A-{uuid.uuid4().hex[:6]}",
                    conversation_id=conv_a.id,
                    user_id=cust_a.id,
                    assigned_agent_id=agent.id,
                    order_id=order_a.id,
                    category="complaints",
                    escalation_reason="damaged_product",
                    ai_summary="Customer A reported damaged item.",
                    status="open",
                )
                session.add_all([refund_a, msg_a, ticket_a])
                await session.flush()

                fb_a = Feedback(message_id=msg_a.id, user_id=cust_a.id, rating=1)
                t_msg_a = TicketMessage(
                    ticket_id=ticket_a.id,
                    sender_id=cust_a.id,
                    sender_role="customer",
                    content="Please help.",
                )
                session.add_all([fb_a, t_msg_a])
                await session.commit()

                def _tok(u: User, role_override: str | None = None) -> str:
                    token, _ = create_access_token(
                        subject=str(u.id),
                        role=role_override or u.role.name,
                        settings=settings,
                    )
                    return token

                yield {
                    "settings": settings,
                    "db_url": db_url,
                    "cust_a": cust_a,
                    "cust_b": cust_b,
                    "agent": agent,
                    "admin": admin,
                    "inactive": inactive,
                    "tokens": {
                        "cust_a": _tok(cust_a),
                        "cust_b": _tok(cust_b),
                        "agent": _tok(agent),
                        "admin": _tok(admin),
                        "inactive": _tok(inactive),
                        # Forged/stale JWT claiming admin role for Customer A
                        "cust_a_stale_admin_claim": _tok(cust_a, role_override="admin"),
                    },
                    "resources": {
                        "order_a": str(order_a.id),
                        "order_a_number": order_a.order_number,
                        "refund_a": str(refund_a.id),
                        "refund_a_number": refund_a.refund_number,
                        "conv_a": str(conv_a.id),
                        "msg_a": str(msg_a.id),
                        "fb_a": str(fb_a.id),
                        "ticket_a": str(ticket_a.id),
                        "t_msg_a": str(t_msg_a.id),
                    },
                }
        finally:
            await engine.dispose()


def test_unknown_roles_are_denied_by_default() -> None:
    """Verify unknown role names are denied by has_role and has_permission."""
    assert has_role("superuser", [RoleName.ADMIN]) is False
    assert has_permission("superuser", Permission.KB_MANAGE) is False
    assert has_permission("customer", Permission.TICKET_RESOLVE) is False
    assert has_permission("agent", Permission.KB_MANAGE) is False
    assert has_permission("admin", Permission.ORDER_READ_OWN) is False


def test_authentication_and_inactive_user_rejection(rbac_fixture: dict) -> None:
    """Verify 401 on missing/invalid auth and 403 + audit on inactive account."""
    app = _build_rbac_test_app(rbac_fixture["settings"])
    with TestClient(app) as client:
        assert client.get("/_test/customer-only").status_code == 401
        assert (
            client.get(
                "/_test/customer-only",
                headers={"Authorization": "Bearer invalid.jwt.token"},
            ).status_code
            == 401
        )
        assert (
            client.get(
                "/_test/customer-only",
                headers={"Authorization": f"Bearer {rbac_fixture['tokens']['inactive']}"},
            ).status_code
            == 403
        )


def test_role_permission_matrix_across_customer_agent_admin(rbac_fixture: dict) -> None:
    """Verify complete permission matrix for customer, agent, and admin."""
    app = _build_rbac_test_app(rbac_fixture["settings"])
    tokens = rbac_fixture["tokens"]

    with TestClient(app) as client:
        # Customer: allowed customer-only; denied agent/admin/resolve/kb/eval
        assert (
            client.get(
                "/_test/customer-only",
                headers={"Authorization": f"Bearer {tokens['cust_a']}"},
            ).status_code
            == 200
        )
        assert (
            client.get(
                "/_test/agent-or-admin",
                headers={"Authorization": f"Bearer {tokens['cust_a']}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/_test/tickets/resolve",
                headers={"Authorization": f"Bearer {tokens['cust_a']}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/_test/kb/manage",
                headers={"Authorization": f"Bearer {tokens['cust_a']}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/_test/eval/run",
                headers={"Authorization": f"Bearer {tokens['cust_a']}"},
            ).status_code
            == 403
        )

        # Stale/forged JWT role="admin" for Customer A must still be denied (uses DB role!)
        assert (
            client.post(
                "/_test/kb/manage",
                headers={"Authorization": f"Bearer {tokens['cust_a_stale_admin_claim']}"},
            ).status_code
            == 403
        )

        # Agent: allowed agent-or-admin & ticket resolve; denied kb/eval/customer-only
        assert (
            client.get(
                "/_test/agent-or-admin",
                headers={"Authorization": f"Bearer {tokens['agent']}"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/_test/tickets/resolve",
                headers={"Authorization": f"Bearer {tokens['agent']}"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/_test/kb/manage",
                headers={"Authorization": f"Bearer {tokens['agent']}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/_test/eval/run",
                headers={"Authorization": f"Bearer {tokens['agent']}"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/_test/customer-only",
                headers={"Authorization": f"Bearer {tokens['agent']}"},
            ).status_code
            == 403
        )

        # Admin: allowed ticket ops, kb, eval; denied customer-only
        assert (
            client.get(
                "/_test/agent-or-admin",
                headers={"Authorization": f"Bearer {tokens['admin']}"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/_test/tickets/resolve",
                headers={"Authorization": f"Bearer {tokens['admin']}"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/_test/kb/manage",
                headers={"Authorization": f"Bearer {tokens['admin']}"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/_test/eval/run",
                headers={"Authorization": f"Bearer {tokens['admin']}"},
            ).status_code
            == 200
        )
        assert (
            client.get(
                "/_test/customer-only",
                headers={"Authorization": f"Bearer {tokens['admin']}"},
            ).status_code
            == 403
        )


def test_resource_ownership_and_nested_isolation(rbac_fixture: dict) -> None:
    """Verify Customer A accesses own resources, Customer B gets 404, Agent/Admin ticket access."""
    app = _build_rbac_test_app(rbac_fixture["settings"])
    tokens = rbac_fixture["tokens"]
    res = rbac_fixture["resources"]

    owned_paths = [
        f"/_test/orders/{res['order_a']}",
        f"/_test/refunds/{res['refund_a']}",
        f"/_test/conversations/{res['conv_a']}",
        f"/_test/messages/{res['msg_a']}",
        f"/_test/feedback/{res['fb_a']}",
        f"/_test/tickets/{res['ticket_a']}",
        f"/_test/ticket-messages/{res['t_msg_a']}",
    ]

    with TestClient(app) as client:
        # Customer A can read all own resources (including nested)
        for path in owned_paths:
            assert (
                client.get(
                    path, headers={"Authorization": f"Bearer {tokens['cust_a']}"}
                ).status_code
                == 200
            )

        # Customer B gets 404 on every Customer A resource
        for path in owned_paths:
            assert (
                client.get(
                    path, headers={"Authorization": f"Bearer {tokens['cust_b']}"}
                ).status_code
                == 404
            )

        # Agent & Admin can view Customer A's escalated ticket & ticket message
        for actor in ("agent", "admin"):
            assert (
                client.get(
                    f"/_test/tickets/{res['ticket_a']}",
                    headers={"Authorization": f"Bearer {tokens[actor]}"},
                ).status_code
                == 200
            )
            assert (
                client.get(
                    f"/_test/ticket-messages/{res['t_msg_a']}",
                    headers={"Authorization": f"Bearer {tokens[actor]}"},
                ).status_code
                == 200
            )

        # Admin does NOT have unrestricted access to Customer A's private order/conversation
        assert (
            client.get(
                f"/_test/orders/{res['order_a']}",
                headers={"Authorization": f"Bearer {tokens['admin']}"},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/_test/conversations/{res['conv_a']}",
                headers={"Authorization": f"Bearer {tokens['admin']}"},
            ).status_code
            == 404
        )


def test_live_role_change_deactivation_and_audit_persistence(rbac_fixture: dict) -> None:
    """Verify live role updates, deactivation, idempotent roles, and isolated audit persistence."""
    settings = rbac_fixture["settings"]
    app = _build_rbac_test_app(settings)

    async def _setup_temp_user() -> tuple[uuid.UUID, str]:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                roles = await ensure_reference_roles(session)
                u = User(
                    role_id=roles["customer"].id,
                    email=f"live_rbac_{uuid.uuid4().hex[:6]}@shopease.synthetic",
                    password_hash=hash_password("SyntheticPass123"),
                    full_name="Live RBAC",
                    is_active=True,
                )
                session.add(u)
                await session.commit()
                tok, _ = create_access_token(subject=str(u.id), role="customer", settings=settings)
                return u.id, tok
        finally:
            await engine.dispose()

    user_id, token = asyncio.run(_setup_temp_user())

    with TestClient(app) as client:
        assert (
            client.get(
                "/_test/agent-or-admin", headers={"Authorization": f"Bearer {token}"}
            ).status_code
            == 403
        )

    async def _promote_to_agent() -> None:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                roles = await ensure_reference_roles(session)
                u = await session.scalar(select(User).where(User.id == user_id))
                assert u is not None
                u.role_id = roles["agent"].id
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(_promote_to_agent())

    with TestClient(app) as client:
        # Even with original JWT claiming customer, live DB role=agent grants access
        assert (
            client.get(
                "/_test/agent-or-admin", headers={"Authorization": f"Bearer {token}"}
            ).status_code
            == 200
        )

    async def _verify_audits_and_roles() -> None:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                role_count = await session.scalar(select(func.count(Role.id)))
                assert role_count == 3

                actions = (
                    await session.scalars(
                        select(AuditLog.action).where(AuditLog.outcome == "denied")
                    )
                ).all()
                assert "authz.permission_denied" in actions
                assert "authz.ownership_denied" in actions
                assert "authz.inactive_account_rejected" in actions
        finally:
            await engine.dispose()

    asyncio.run(_verify_audits_and_roles())


def test_order_and_refund_number_lookups_and_unknown_role_denial(rbac_fixture: dict) -> None:
    """Verify owner-scoped order_number/refund_number lookups and unknown role denial."""
    settings = rbac_fixture["settings"]
    app = _build_rbac_test_app(settings)
    tokens = rbac_fixture["tokens"]
    res = rbac_fixture["resources"]

    with TestClient(app) as client:
        # Customer A succeeds by order_number and refund_number
        assert (
            client.get(
                f"/_test/by-number/orders/{res['order_a_number']}",
                headers={"Authorization": f"Bearer {tokens['cust_a']}"},
            ).status_code
            == 200
        )
        assert (
            client.get(
                f"/_test/by-number/refunds/{res['refund_a_number']}",
                headers={"Authorization": f"Bearer {tokens['cust_a']}"},
            ).status_code
            == 200
        )

        # Customer B gets 404 by order_number and refund_number
        assert (
            client.get(
                f"/_test/by-number/orders/{res['order_a_number']}",
                headers={"Authorization": f"Bearer {tokens['cust_b']}"},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/_test/by-number/refunds/{res['refund_a_number']}",
                headers={"Authorization": f"Bearer {tokens['cust_b']}"},
            ).status_code
            == 404
        )

        # Agent/Admin denied 403 on strict customer-only order/refund endpoints
        assert (
            client.get(
                f"/_test/strict-customer-orders/{res['order_a']}",
                headers={"Authorization": f"Bearer {tokens['agent']}"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/_test/by-number/orders/{res['order_a_number']}",
                headers={"Authorization": f"Bearer {tokens['admin']}"},
            ).status_code
            == 403
        )

    # Unknown role owning an order must still be denied 403
    async def _test_unknown_role_owner() -> tuple[str, str]:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                unk_role = Role(name=f"unk_{uuid.uuid4().hex[:6]}", description="Unknown")
                session.add(unk_role)
                await session.flush()
                unk_user = User(
                    role_id=unk_role.id,
                    email=f"unk_{uuid.uuid4().hex[:6]}@shopease.synthetic",
                    password_hash=hash_password("SyntheticPass123"),
                    full_name="Unknown Role",
                    is_active=True,
                )
                session.add(unk_user)
                await session.flush()
                unk_order = Order(
                    order_number=f"ORD-UNK-{uuid.uuid4().hex[:6]}",
                    user_id=unk_user.id,
                    status="processing",
                    total_amount=Decimal("10.00"),
                )
                session.add(unk_order)
                await session.commit()
                tok, _ = create_access_token(
                    subject=str(unk_user.id), role=unk_role.name, settings=settings
                )
                return tok, str(unk_order.id)
        finally:
            await engine.dispose()

    unk_tok, unk_order_id = asyncio.run(_test_unknown_role_owner())
    with TestClient(app) as client:
        assert (
            client.get(
                f"/_test/strict-customer-orders/{unk_order_id}",
                headers={"Authorization": f"Bearer {unk_tok}"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/_test/orders/{unk_order_id}",
                headers={"Authorization": f"Bearer {unk_tok}"},
            ).status_code
            == 403
        )
