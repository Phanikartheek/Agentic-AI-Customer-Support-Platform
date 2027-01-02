"""Owner-scoped deterministic backend tools for the SupportIQ agent."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import Order, OrderItem, Product, Refund, Ticket, TicketMessage
from app.rag.service import build_embedding_provider, format_citations, retrieve_chunks
from app.services.policy import add_business_days, return_check


async def tool_track_order(
    db: AsyncSession, *, user_id: uuid.UUID, order_number: str
) -> dict[str, Any]:
    """Fetch owner-scoped order tracking details from PostgreSQL."""
    order = await db.scalar(
        select(Order).where(Order.order_number == order_number, Order.user_id == user_id)
    )
    if order is None:
        return {"found": False, "order_number": order_number}

    items = (await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id))).all()
    return {
        "found": True,
        "order_id": str(order.id),
        "order_number": order.order_number,
        "status": order.status,
        "carrier": order.carrier,
        "tracking_number": order.tracking_number,
        "estimated_delivery_at": (
            order.estimated_delivery_at.isoformat() if order.estimated_delivery_at else None
        ),
        "actual_delivery_at": (order.delivered_at.isoformat() if order.delivered_at else None),
        "total_amount": str(order.total_amount),
        "item_count": len(items),
    }


async def tool_check_refund(
    db: AsyncSession, *, user_id: uuid.UUID, refund_number: str
) -> dict[str, Any]:
    """Fetch owner-scoped refund status and deterministic 5-7 business day ETA."""
    refund = await db.scalar(
        select(Refund).where(Refund.refund_number == refund_number, Refund.user_id == user_id)
    )
    if refund is None:
        return {"found": False, "refund_number": refund_number}

    eta_from = eta_to = None
    if refund.approved_at and refund.status in {"approved", "processing"}:
        eta_from = add_business_days(refund.approved_at, 5).isoformat()
        eta_to = add_business_days(refund.approved_at, 7).isoformat()

    return {
        "found": True,
        "refund_number": refund.refund_number,
        "status": refund.status,
        "amount": str(refund.amount),
        "reason": refund.reason,
        "eta_from": eta_from,
        "eta_to": eta_to,
    }


async def tool_check_ticket(
    db: AsyncSession, *, user_id: uuid.UUID, ticket_number: str
) -> dict[str, Any]:
    """Fetch owner-scoped customer-visible ticket status and latest reply."""
    ticket = await db.scalar(
        select(Ticket).where(Ticket.ticket_number == ticket_number, Ticket.user_id == user_id)
    )
    if ticket is None:
        return {"found": False, "ticket_number": ticket_number}

    replies = (
        await db.scalars(
            select(TicketMessage)
            .where(TicketMessage.ticket_id == ticket.id)
            .order_by(TicketMessage.created_at.asc(), TicketMessage.id.asc())
        )
    ).all()
    latest = replies[-1] if replies else None
    return {
        "found": True,
        "ticket_id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "category": ticket.category,
        "status": ticket.status,
        "priority": ticket.priority,
        "created_at": ticket.created_at.isoformat(),
        "resolved_at": ticket.resolved_at.isoformat() if ticket.resolved_at else None,
        "reply_count": len(replies),
        "latest_reply": (
            {"sender_role": latest.sender_role, "content": latest.content} if latest else None
        ),
    }


async def tool_check_return_eligibility(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    order_number: str,
    is_damaged: bool = False,
) -> dict[str, Any]:
    """Run deterministic policy return_check across the authenticated user's order items."""
    order = await db.scalar(
        select(Order).where(Order.order_number == order_number, Order.user_id == user_id)
    )
    if order is None:
        return {"found": False, "order_number": order_number}

    rows = (
        await db.execute(
            select(OrderItem, Product)
            .join(Product, Product.id == OrderItem.product_id)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.id)
        )
    ).all()
    if not rows:
        return {"found": True, "order_number": order_number, "items": []}

    now = datetime.now(UTC)
    evaluations = []
    any_human_review = False
    for item, product in rows:
        res = return_check(
            item.category_snapshot,
            product.is_returnable,
            order.status,
            order.delivered_at,
            is_damaged,
            now=now,
        )
        if res["requires_human_review"]:
            any_human_review = True
        evaluations.append(
            {
                "product_name": product.name,
                "category": item.category_snapshot,
                "eligible": res["eligible"],
                "window_days": res["window_days"],
                "requires_human_review": res["requires_human_review"],
                "reason": res["reason"],
            }
        )
    return {
        "found": True,
        "order_id": str(order.id),
        "order_number": order.order_number,
        "requires_human_review": any_human_review,
        "items": evaluations,
    }


async def tool_search_knowledge(
    db: AsyncSession, *, settings: Settings, query: str
) -> dict[str, Any]:
    """Retrieve grounded ShopEase policy/product chunks with traceable citations."""
    embedder = build_embedding_provider(settings)
    try:
        chunks, latency_ms = await retrieve_chunks(
            db,
            query=query,
            embedder=embedder,
            top_k=settings.rag_top_k,
            min_score=settings.rag_min_relevance_score,
        )
    finally:
        aclose = getattr(embedder, "aclose", None)
        if aclose is not None:
            await aclose()

    return {
        "found": len(chunks) > 0,
        "latency_ms": latency_ms,
        "citations": format_citations(chunks),
        "excerpts": [c.content for c in chunks],
        "chunks": [
            {
                "document_id": str(c.document_id),
                "title": c.title,
                "version": c.version,
                "content": c.content,
            }
            for c in chunks
        ],
    }
