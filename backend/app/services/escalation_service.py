"""Human-in-the-loop ticket escalation service with duplicate prevention."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.llm.gateway import Provider
from app.llm.service import synthesize_escalation_summary
from app.models.audit import AuditLog
from app.models.commerce import Order
from app.models.conversation import Conversation, Message, Ticket
from app.models.user import Role, User


def format_structured_summary(
    *,
    customer_issue: str,
    verified_references: list[str],
    verified_findings: str,
    escalation_reason: str,
    actions_taken: str,
    recommended_next_action: str,
) -> str:
    """Format a structured, clearly labeled internal handoff summary."""
    refs_txt = ", ".join(verified_references) if verified_references else "None"
    return (
        "[AI-Generated Summary — Verify Transcript]\n"
        f"Customer Issue (Claimed): {customer_issue}\n"
        f"Verified References: {refs_txt}\n"
        f"Verified Findings: {verified_findings}\n"
        f"Escalation Reason: {escalation_reason}\n"
        f"Actions Taken: {actions_taken}\n"
        f"Recommended Next Action: {recommended_next_action}"
    )


def build_ai_summary(
    messages: list[Message],
    reason: str,
    *,
    verified_references: list[str] | None = None,
    verified_findings: list[str] | None = None,
    actions_taken: list[str] | None = None,
    recommended_action: str | None = None,
) -> str:
    """Create a deterministic structured AI summary distinguishable from raw transcripts."""
    cust_snippets = [
        f"[{m.sender_type}] {m.content.strip()[:160]}"
        for m in messages
        if m.sender_type == "customer" and m.content.strip()
    ][-3:]
    if not cust_snippets:
        cust_snippets = [
            f"[{m.sender_type}] {m.content.strip()[:160]}"
            for m in messages[-3:]
            if m.content.strip()
        ]
    customer_issue = " | ".join(cust_snippets) if cust_snippets else "No prior customer messages."
    findings_txt = (
        "; ".join(verified_findings)
        if verified_findings
        else "No transactional tool verification completed yet; verify against records."
    )
    actions_txt = (
        "; ".join(actions_taken)
        if actions_taken
        else "Escalated conversation to human support; ticket created."
    )
    next_txt = (
        recommended_action
        or "Review full conversation transcript, verify order/account records, and reply."
    )
    return format_structured_summary(
        customer_issue=customer_issue,
        verified_references=verified_references or [],
        verified_findings=findings_txt,
        escalation_reason=reason,
        actions_taken=actions_txt,
        recommended_next_action=next_txt,
    )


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
    settings: Settings | None = None,
    primary_provider: Provider | None = None,
    fallback_provider: Provider | None = None,
    request_id: str | None = None,
    verified_references: list[str] | None = None,
    verified_findings: list[str] | None = None,
    actions_taken: list[str] | None = None,
) -> tuple[Ticket, bool]:
    """Create a support ticket for a conversation or return existing active ticket."""
    # Serialize concurrent escalations on the same conversation without row-lock deadlocks.
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(str(conversation.id)))))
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

    refs = list(verified_references or [])
    if order_id is not None:
        ord_row = await db.get(Order, order_id)
        if ord_row is not None and ord_row.order_number not in refs:
            refs.append(ord_row.order_number)

    findings = list(verified_findings or [])
    actions = list(actions_taken or ["Escalated conversation to human support; ticket created."])

    summary_text: str | None = None
    if settings is not None and settings.llm_enabled:
        try:
            llm_summary = await synthesize_escalation_summary(
                messages=[f"[{m.sender_type}] {m.content}" for m in messages],
                escalation_reason=escalation_reason,
                allowed_references={r.upper() for r in refs},
                verified_findings=findings,
                actions_taken=actions,
                settings=settings,
                primary=primary_provider,
                fallback=fallback_provider,
                db=db,
                conversation_id=conversation.id,
                request_id=request_id,
            )
            if llm_summary is not None:
                summary_text = format_structured_summary(
                    customer_issue=llm_summary.customer_issue,
                    verified_references=llm_summary.verified_references or refs,
                    verified_findings=llm_summary.verified_findings,
                    escalation_reason=escalation_reason,
                    actions_taken=llm_summary.actions_taken,
                    recommended_next_action=llm_summary.outstanding_and_next_action,
                )
        except Exception:
            summary_text = None

    if not summary_text:
        summary_text = build_ai_summary(
            list(messages),
            escalation_reason,
            verified_references=refs,
            verified_findings=findings,
            actions_taken=actions,
        )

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
        ai_summary=summary_text,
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
