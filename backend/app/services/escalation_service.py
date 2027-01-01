"""Human-in-the-loop ticket escalation service with duplicate prevention."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.conversation import Conversation, Message, Ticket
from app.models.user import Role, User


def build_ai_summary(messages: list[Message], reason: str) -> str:
    """Create a clearly labeled AI summary distinguishable from raw customer messages."""
    snippets = [f"[{m.sender_type}] {m.content[:140]}" for m in messages[-6:] if m.content.strip()]
    transcript = " | ".join(snippets) if snippets else "No prior messages."
    return f"[AI-Generated Summary — Verify Transcript] Reason: {reason} | Recent: {transcript}"


async def _pick_least_loaded_agent(db: AsyncSession) -> uuid.UUID | None:
    """Assign an active support agent with the fewest open/in-progress tickets."""
    agent_id = await db.scalar(
        select(User.id)
        .join(Role, Role.id == User.role_id)
        .outerjoin(
            Ticket,
            (Ticket.assigned_agent_id == User.id) & (Ticket.status.in_(["open", "in_progress"])),
        )
        .where(Role.name == "agent", User.is_active.is_(True))
        .group_by(User.id)
        .order_by(func.count(Ticket.id).asc(), User.created_at.asc())
        .limit(1)
    )
    return agent_id


async def create_or_get_escalation_ticket(
    db: AsyncSession,
    *,
    conversation: Conversation,
    user: User,
    category: str,
    escalation_reason: str,
    priority: str = "medium",
    order_id: uuid.UUID | None = None,
) -> tuple[Ticket, bool]:
    """Create a support ticket for a conversation or return existing active ticket."""
    existing = await db.scalar(
        select(Ticket)
        .where(
            Ticket.conversation_id == conversation.id,
            Ticket.status.in_(["open", "in_progress"]),
        )
        .limit(1)
    )
    if existing is not None:
        return existing, False

    messages = (
        await db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at.asc())
        )
    ).all()

    assigned_agent_id = await _pick_least_loaded_agent(db)
    ticket = Ticket(
        ticket_number=f"TKT-{uuid.uuid4().hex[:8].upper()}",
        conversation_id=conversation.id,
        user_id=user.id,
        order_id=order_id,
        assigned_agent_id=assigned_agent_id,
        category=category[:50],
        priority=priority if priority in {"low", "medium", "high", "urgent"} else "medium",
        status="open",
        escalation_reason=escalation_reason,
        ai_summary=build_ai_summary(list(messages), escalation_reason),
    )
    db.add(ticket)
    conversation.status = "escalated"
    await db.flush()

    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="ticket_escalated",
            resource_type="ticket",
            resource_id=str(ticket.id),
            outcome="success",
            details_json={"priority": ticket.priority, "category": ticket.category},
        )
    )
    await db.flush()
    return ticket, True
