"""Customer commerce and shared support ticket endpoints."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_user
from app.core.permissions import RoleName
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.session import get_db
from app.dependencies.authorization import (
    require_agent_or_admin,
    require_customer,
    require_order_owner_by_number,
    require_owner_or_allowed_roles,
    require_refund_owner_by_number,
    require_roles,
)
from app.models import Order, OrderItem, Product, Refund, Ticket, TicketMessage, User
from app.services.authorization_service import OwnedResourceType
from app.services.policy import add_business_days, return_check


async def limit(request: Request, user: Annotated[User, Depends(get_current_user)]) -> None:
    if not hasattr(request.app.state, "business_limiter"):
        request.app.state.business_limiter = SlidingWindowRateLimiter(60, 60)
    request.app.state.business_limiter.check(str(user.id))


router = APIRouter(dependencies=[Depends(limit)])
DB = Annotated[AsyncSession, Depends(get_db)]
Customer = Annotated[User, Depends(require_customer)]
Reader = Annotated[User, Depends(require_roles(RoleName.CUSTOMER, RoleName.AGENT, RoleName.ADMIN))]
Staff = Annotated[User, Depends(require_agent_or_admin)]
OwnOrder = Annotated[Order, Depends(require_order_owner_by_number())]
OwnRefund = Annotated[Refund, Depends(require_refund_owner_by_number())]
AccessibleTicket = Annotated[
    Ticket,
    Depends(
        require_owner_or_allowed_roles(
            OwnedResourceType.TICKET,
            allowed_roles=(RoleName.AGENT, RoleName.ADMIN),
            param_name="id",
        )
    ),
]
Page = Annotated[int, Query(ge=1, le=1000000)]
Size = Annotated[int, Query(ge=1, le=100)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Check(Input):
    order_item_id: UUID
    is_damaged: StrictBool


class Reply(Input):
    content: Body


class Resolution(Input):
    resolution_note: Body


def tracking(order: Order) -> dict:
    return dict(
        order_number=order.order_number,
        status=order.status,
        carrier=order.carrier,
        tracking_number=order.tracking_number,
        ordered_at=order.ordered_at,
        estimated_delivery_at=order.estimated_delivery_at,
        delivered_at=order.delivered_at,
    )


async def paginate(db, stmt, page, size, serialize):
    rows = (await db.scalars(stmt.offset((page - 1) * size).limit(size + 1))).all()
    return dict(
        page=page,
        page_size=size,
        has_more=len(rows) > size,
        items=[serialize(row) for row in rows[:size]],
    )


@router.get("/orders")
async def orders(db: DB, user: Customer, page: Page = 1, page_size: Size = 20) -> dict:
    stmt = select(Order).where(Order.user_id == user.id).order_by(Order.ordered_at.desc(), Order.id)
    return await paginate(db, stmt, page, page_size, tracking)


@router.get("/orders/{order_number}")
async def track(order_number: str, order: OwnOrder, db: DB) -> dict:
    items = await db.execute(
        select(
            OrderItem.id.label("order_item_id"),
            Product.name,
            OrderItem.quantity,
            OrderItem.category_snapshot.label("category"),
        )
        .join(Product, Product.id == OrderItem.product_id)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.id)
    )
    return {**tracking(order), "items": [dict(row) for row in items.mappings()]}


@router.post("/orders/{order_number}/return-check")
async def check_item(order_number: str, order: OwnOrder, body: Check, db: DB) -> dict:
    row = (
        await db.execute(
            select(OrderItem.category_snapshot, Product.is_returnable)
            .join(Product, Product.id == OrderItem.product_id)
            .where(OrderItem.order_id == order.id, OrderItem.id == body.order_item_id)
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Order item not found.")
    return {
        "order_number": order.order_number,
        **return_check(*row, order.status, order.delivered_at, body.is_damaged, datetime.now(UTC)),
    }


@router.get("/refunds/{refund_number}")
async def refund_status(refund_number: str, refund: OwnRefund) -> dict:
    start = refund.approved_at if refund.status in {"approved", "processing"} else None
    return dict(
        refund_number=refund.refund_number,
        status=refund.status,
        amount=refund.amount,
        approved_at=refund.approved_at,
        expected_settlement_at=refund.expected_settlement_at,
        eta_from=add_business_days(start, 5) if start else None,
        eta_to=add_business_days(start, 7) if start else None,
    )


def summary(ticket: Ticket) -> dict:
    return dict(
        ticket_id=ticket.id,
        ticket_number=ticket.ticket_number,
        category=ticket.category,
        status=ticket.status,
        priority=ticket.priority,
        created_at=ticket.created_at,
        resolved_at=ticket.resolved_at,
    )


@router.get("/tickets")
async def tickets(db: DB, user: Reader, page: Page = 1, page_size: Size = 20) -> dict:
    stmt = select(Ticket).order_by(Ticket.created_at.desc(), Ticket.id)
    if user.role.name == RoleName.CUSTOMER:
        stmt = stmt.where(Ticket.user_id == user.id)
    return await paginate(db, stmt, page, page_size, summary)


def message_view(msg: TicketMessage) -> dict:
    return dict(
        id=msg.id, content=msg.content, sender_role=msg.sender_role, created_at=msg.created_at
    )


@router.get("/tickets/{id}")
async def thread(id: UUID, ticket: AccessibleTicket, db: DB) -> dict:
    messages = await db.scalars(
        select(TicketMessage)
        .where(TicketMessage.ticket_id == ticket.id)
        .order_by(TicketMessage.created_at, TicketMessage.id)
    )
    return {
        **summary(ticket),
        "ai_summary": ticket.ai_summary,
        "replies": [message_view(m) for m in messages],
    }


async def append_message(
    db: DB, ticket: Ticket, user: User, content: str, *, resolve: bool = False
) -> dict:
    # Re-read status under a row lock so concurrent replies cannot follow resolution.
    stmt = (
        select(Ticket)
        .where(Ticket.id == ticket.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user.role.name == RoleName.CUSTOMER:
        stmt = stmt.where(Ticket.user_id == user.id)
    locked = await db.scalar(stmt)
    if locked is None:
        raise HTTPException(404, "Ticket not found.")
    if locked.status not in {"open", "in_progress"}:
        raise HTTPException(409, "Ticket is no longer open.")
    msg = TicketMessage(
        ticket_id=locked.id, sender_id=user.id, sender_role=user.role.name, content=content
    )
    db.add(msg)
    if resolve:
        locked.status = "resolved"
        locked.resolved_at = datetime.now(UTC)
    await db.flush()
    return summary(locked) if resolve else message_view(msg)


@router.post("/tickets/{id}/replies", status_code=201)
async def reply(id: UUID, body: Reply, user: Reader, ticket: AccessibleTicket, db: DB) -> dict:
    return await append_message(db, ticket, user, body.content)


@router.patch("/tickets/{id}/resolve")
async def resolve_ticket(
    id: UUID, body: Resolution, user: Staff, ticket: AccessibleTicket, db: DB
) -> dict:
    return await append_message(db, ticket, user, body.resolution_note, resolve=True)
