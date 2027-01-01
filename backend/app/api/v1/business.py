"""Customer commerce and shared support ticket endpoints."""

from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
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
from app.schemas.business import (
    CustomerTicketDetailResponse,
    OrderDetailResponse,
    OrderItemView,
    OrderTrackingResponse,
    PaginatedOrdersResponse,
    PaginatedTicketsResponse,
    RefundStatusResponse,
    ReturnCheckRequest,
    ReturnCheckResponse,
    TicketDetailResponse,
    TicketMessageResponse,
    TicketReplyRequest,
    TicketResolutionRequest,
    TicketSummaryResponse,
)
from app.services.authorization_service import OwnedResourceType
from app.services.policy import add_business_days, return_check


async def limit(request: Request, user: Annotated[User, Depends(get_current_user)]) -> None:
    """Enforce per-user 60 req/min sliding-window rate limit across business routes."""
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


def tracking(order: Order) -> OrderTrackingResponse:
    """Serialize Order ORM row to OrderTrackingResponse."""
    return OrderTrackingResponse(
        order_number=order.order_number,
        status=order.status,
        carrier=order.carrier,
        tracking_number=order.tracking_number,
        ordered_at=order.ordered_at,
        estimated_delivery_at=order.estimated_delivery_at,
        delivered_at=order.delivered_at,
    )


async def paginate(
    db: AsyncSession, stmt: Any, page: int, size: int, serialize: Any
) -> dict[str, Any]:
    """Execute offset/limit pagination with has_more lookahead."""
    rows = (await db.scalars(stmt.offset((page - 1) * size).limit(size + 1))).all()
    return {
        "page": page,
        "page_size": size,
        "has_more": len(rows) > size,
        "items": [serialize(row) for row in rows[:size]],
    }


@router.get(
    "/orders",
    response_model=PaginatedOrdersResponse,
    tags=["Orders"],
    summary="List authenticated customer's orders",
)
async def orders(
    db: DB, user: Customer, page: Page = 1, page_size: Size = 20
) -> PaginatedOrdersResponse:
    """Return paginated orders belonging strictly to the authenticated customer."""
    stmt = select(Order).where(Order.user_id == user.id).order_by(Order.ordered_at.desc(), Order.id)
    data = await paginate(db, stmt, page, page_size, tracking)
    return PaginatedOrdersResponse(**data)


@router.get(
    "/orders/{order_number}",
    response_model=OrderDetailResponse,
    tags=["Orders"],
    summary="Get order tracking details",
)
async def track(order_number: str, order: OwnOrder, db: DB) -> OrderDetailResponse:
    """Return tracking metadata and line items for an owned order."""
    items_res = await db.execute(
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
    item_views = [OrderItemView(**dict(row)) for row in items_res.mappings()]
    return OrderDetailResponse(**tracking(order).model_dump(), items=item_views)


@router.post(
    "/orders/{order_number}/return-check",
    response_model=ReturnCheckResponse,
    tags=["Orders"],
    summary="Check deterministic return eligibility for an order item",
)
async def check_item(
    order_number: str, order: OwnOrder, body: ReturnCheckRequest, db: DB
) -> ReturnCheckResponse:
    """Compute category-based return eligibility without creating returns or tickets."""
    row = (
        await db.execute(
            select(OrderItem.category_snapshot, Product.is_returnable)
            .join(Product, Product.id == OrderItem.product_id)
            .where(OrderItem.order_id == order.id, OrderItem.id == body.order_item_id)
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order item not found.")
    result = return_check(
        *row, order.status, order.delivered_at, body.is_damaged, datetime.now(UTC)
    )
    return ReturnCheckResponse(order_number=order.order_number, **result)


@router.get(
    "/refunds/{refund_number}",
    response_model=RefundStatusResponse,
    tags=["Refunds"],
    summary="Get refund status and 5-7 business day settlement ETA",
)
async def refund_status(refund_number: str, refund: OwnRefund) -> RefundStatusResponse:
    """Return verified refund status and business-day settlement window when applicable."""
    start = refund.approved_at if refund.status in {"approved", "processing"} else None
    return RefundStatusResponse(
        refund_number=refund.refund_number,
        status=refund.status,
        amount=refund.amount,
        approved_at=refund.approved_at,
        expected_settlement_at=refund.expected_settlement_at,
        eta_from=add_business_days(start, 5) if start else None,
        eta_to=add_business_days(start, 7) if start else None,
    )


def summary(ticket: Ticket) -> TicketSummaryResponse:
    """Serialize Ticket ORM row to TicketSummaryResponse."""
    return TicketSummaryResponse(
        ticket_id=ticket.id,
        ticket_number=ticket.ticket_number,
        category=ticket.category,
        status=ticket.status,
        priority=ticket.priority,
        created_at=ticket.created_at,
        resolved_at=ticket.resolved_at,
    )


@router.get(
    "/tickets",
    response_model=PaginatedTicketsResponse,
    tags=["Tickets"],
    summary="List customer's own tickets or staff support queue",
)
async def tickets(
    db: DB, user: Reader, page: Page = 1, page_size: Size = 20
) -> PaginatedTicketsResponse:
    """Return paginated tickets scoped to customer owner or full queue for staff."""
    stmt = select(Ticket).order_by(Ticket.created_at.desc(), Ticket.id)
    if user.role.name == RoleName.CUSTOMER:
        stmt = stmt.where(Ticket.user_id == user.id)
    data = await paginate(db, stmt, page, page_size, summary)
    return PaginatedTicketsResponse(**data)


def message_view(msg: TicketMessage) -> TicketMessageResponse:
    """Serialize TicketMessage ORM row to TicketMessageResponse."""
    return TicketMessageResponse(
        id=msg.id,
        content=msg.content,
        sender_role=msg.sender_role,
        created_at=msg.created_at,
    )


@router.get(
    "/tickets/{id}",
    response_model=TicketDetailResponse | CustomerTicketDetailResponse,
    tags=["Tickets"],
    summary="Get support ticket details and chronological replies",
)
async def thread(
    id: UUID, ticket: AccessibleTicket, user: Reader, db: DB
) -> TicketDetailResponse | CustomerTicketDetailResponse:
    """Return customer-safe ticket details or staff view with internal AI summary."""
    messages = await db.scalars(
        select(TicketMessage)
        .where(TicketMessage.ticket_id == ticket.id)
        .order_by(TicketMessage.created_at, TicketMessage.id)
    )
    reply_views = [message_view(m) for m in messages]
    if user.role.name == RoleName.CUSTOMER:
        return CustomerTicketDetailResponse(**summary(ticket).model_dump(), replies=reply_views)
    return TicketDetailResponse(
        **summary(ticket).model_dump(),
        ai_summary=ticket.ai_summary,
        replies=reply_views,
    )


async def append_message(
    db: AsyncSession, ticket: Ticket, user: User, content: str, *, resolve: bool = False
) -> TicketSummaryResponse | TicketMessageResponse:
    """Append a ticket reply or resolution note under a PostgreSQL row lock."""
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
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found.")
    if locked.status not in {"open", "in_progress"}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ticket is no longer open.")
    msg = TicketMessage(
        ticket_id=locked.id, sender_id=user.id, sender_role=user.role.name, content=content
    )
    db.add(msg)
    if resolve:
        locked.status = "resolved"
        locked.resolved_at = datetime.now(UTC)
    await db.commit()
    return summary(locked) if resolve else message_view(msg)


@router.post(
    "/tickets/{id}/replies",
    response_model=TicketMessageResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Tickets"],
    summary="Post a reply to an open or in-progress ticket",
)
async def reply(
    id: UUID, body: TicketReplyRequest, user: Reader, ticket: AccessibleTicket, db: DB
) -> TicketMessageResponse:
    """Append a customer or staff reply to an active ticket."""
    result = await append_message(db, ticket, user, body.content)
    assert isinstance(result, TicketMessageResponse)
    return result


@router.patch(
    "/tickets/{id}/resolve",
    response_model=TicketSummaryResponse,
    tags=["Tickets"],
    summary="Resolve a support ticket (agent/admin only)",
)
async def resolve_ticket(
    id: UUID, body: TicketResolutionRequest, user: Staff, ticket: AccessibleTicket, db: DB
) -> TicketSummaryResponse:
    """Resolve an active ticket and record a customer-visible resolution note."""
    result = await append_message(db, ticket, user, body.resolution_note, resolve=True)
    assert isinstance(result, TicketSummaryResponse)
    return result
