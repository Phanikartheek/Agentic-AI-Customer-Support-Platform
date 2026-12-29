"""Authorization, idempotent role seeding, and resource ownership verification."""

import uuid
from collections.abc import Iterable
from enum import StrEnum

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.core.permissions import Permission, RoleName, has_permission, has_role
from app.models.commerce import Order, Refund
from app.models.conversation import Conversation, Feedback, Message, Ticket, TicketMessage
from app.models.user import Role, User
from app.services.audit_service import record_isolated_audit_event

DEFAULT_ROLE_DESCRIPTIONS: dict[RoleName, str] = {
    RoleName.CUSTOMER: "Default SupportIQ customer role",
    RoleName.AGENT: "SupportIQ human support agent role",
    RoleName.ADMIN: "SupportIQ platform administrator role",
}


class OwnedResourceType(StrEnum):
    """Supported customer-owned or ticket-accessible resource types."""

    ORDER = "order"
    REFUND = "refund"
    CONVERSATION = "conversation"
    MESSAGE = "message"
    FEEDBACK = "feedback"
    TICKET = "ticket"
    TICKET_MESSAGE = "ticket_message"


async def ensure_reference_roles(db: AsyncSession) -> dict[str, Role]:
    """Idempotently initialize customer, agent, and admin reference roles."""
    rows = [
        {"name": role.value, "description": desc}
        for role, desc in DEFAULT_ROLE_DESCRIPTIONS.items()
    ]
    stmt = pg_insert(Role).values(rows).on_conflict_do_nothing(index_elements=["name"])
    await db.execute(stmt)
    roles = (await db.scalars(select(Role).where(Role.name.in_([r.value for r in RoleName])))).all()
    return {r.name: r for r in roles}


async def authorize_roles(
    current_user: User,
    allowed_roles: Iterable[RoleName | str],
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    resource_type: str = "endpoint",
    resource_id: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> User:
    """Verify current_user holds one of allowed_roles; otherwise audit and raise 403."""
    role_name = current_user.role.name if current_user.role else ""
    if not has_role(role_name, allowed_roles):
        await record_isolated_audit_event(
            session_factory,
            actor_user_id=current_user.id,
            action="authz.permission_denied",
            resource_type=resource_type,
            resource_id=resource_id,
            outcome="denied",
            details_json={
                "user_role": role_name,
                "required_roles": [str(r) for r in allowed_roles],
                "request_id": request_id,
            },
            ip_address=ip_address,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to perform this action.",
        )
    return current_user


async def authorize_permissions(
    current_user: User,
    required_permissions: Iterable[Permission],
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    resource_type: str = "endpoint",
    resource_id: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> User:
    """Verify current_user holds all required permissions; otherwise audit and raise 403."""
    role_name = current_user.role.name if current_user.role else ""
    missing = [p.value for p in required_permissions if not has_permission(role_name, p)]
    if missing:
        await record_isolated_audit_event(
            session_factory,
            actor_user_id=current_user.id,
            action="authz.permission_denied",
            resource_type=resource_type,
            resource_id=resource_id,
            outcome="denied",
            details_json={
                "user_role": role_name,
                "missing_permissions": missing,
                "request_id": request_id,
            },
            ip_address=ip_address,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to perform this action.",
        )
    return current_user


async def _deny_not_found(
    *,
    exists_for_other_user: bool,
    current_user: User,
    resource_type: OwnedResourceType,
    resource_id: uuid.UUID,
    session_factory: async_sessionmaker[AsyncSession] | None,
    request_id: str | None,
    ip_address: str | None,
) -> None:
    if exists_for_other_user:
        await record_isolated_audit_event(
            session_factory,
            actor_user_id=current_user.id,
            action="authz.ownership_denied",
            resource_type=resource_type.value,
            resource_id=str(resource_id),
            outcome="denied",
            details_json={"user_role": current_user.role.name, "request_id": request_id},
            ip_address=ip_address,
        )
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="The requested resource was not found.",
    )


async def get_authorized_resource(
    db: AsyncSession,
    *,
    resource_type: OwnedResourceType,
    resource_id: uuid.UUID,
    current_user: User,
    allowed_roles: Iterable[RoleName | str] = (),
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> Order | Refund | Conversation | Message | Feedback | Ticket | TicketMessage:
    """Load a resource using owner-scoped queries or permitted override roles."""
    role_name = current_user.role.name if current_user.role else ""
    try:
        RoleName(role_name)
    except ValueError:
        await authorize_roles(
            current_user,
            (RoleName.CUSTOMER, RoleName.AGENT, RoleName.ADMIN),
            session_factory=session_factory,
            resource_type=resource_type.value,
            resource_id=str(resource_id),
            request_id=request_id,
            ip_address=ip_address,
        )
    role_override = bool(allowed_roles) and has_role(role_name, allowed_roles)

    if resource_type == OwnedResourceType.ORDER:
        stmt = select(Order).where(Order.id == resource_id)
        if not role_override:
            stmt = stmt.where(Order.user_id == current_user.id)
        record = await db.scalar(stmt)
        if record is not None:
            return record
        exists = await db.scalar(select(Order.id).where(Order.id == resource_id)) is not None
        await _deny_not_found(
            exists_for_other_user=exists,
            current_user=current_user,
            resource_type=resource_type,
            resource_id=resource_id,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    if resource_type == OwnedResourceType.REFUND:
        stmt = select(Refund).where(Refund.id == resource_id)
        if not role_override:
            stmt = stmt.where(Refund.user_id == current_user.id)
        record = await db.scalar(stmt)
        if record is not None:
            return record
        exists = await db.scalar(select(Refund.id).where(Refund.id == resource_id)) is not None
        await _deny_not_found(
            exists_for_other_user=exists,
            current_user=current_user,
            resource_type=resource_type,
            resource_id=resource_id,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    if resource_type == OwnedResourceType.CONVERSATION:
        stmt = select(Conversation).where(Conversation.id == resource_id)
        if not role_override:
            stmt = stmt.where(Conversation.user_id == current_user.id)
        record = await db.scalar(stmt)
        if record is not None:
            return record
        exists = (
            await db.scalar(select(Conversation.id).where(Conversation.id == resource_id))
            is not None
        )
        await _deny_not_found(
            exists_for_other_user=exists,
            current_user=current_user,
            resource_type=resource_type,
            resource_id=resource_id,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    if resource_type == OwnedResourceType.MESSAGE:
        stmt = (
            select(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .options(selectinload(Message.conversation))
            .where(Message.id == resource_id)
        )
        if not role_override:
            stmt = stmt.where(Conversation.user_id == current_user.id)
        record = await db.scalar(stmt)
        if record is not None:
            return record
        exists = await db.scalar(select(Message.id).where(Message.id == resource_id)) is not None
        await _deny_not_found(
            exists_for_other_user=exists,
            current_user=current_user,
            resource_type=resource_type,
            resource_id=resource_id,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    if resource_type == OwnedResourceType.FEEDBACK:
        stmt = (
            select(Feedback)
            .join(Message, Feedback.message_id == Message.id)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(Feedback.id == resource_id)
        )
        if not role_override:
            stmt = stmt.where(
                Feedback.user_id == current_user.id,
                Conversation.user_id == current_user.id,
            )
        record = await db.scalar(stmt)
        if record is not None:
            return record
        exists = await db.scalar(select(Feedback.id).where(Feedback.id == resource_id)) is not None
        await _deny_not_found(
            exists_for_other_user=exists,
            current_user=current_user,
            resource_type=resource_type,
            resource_id=resource_id,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    if resource_type == OwnedResourceType.TICKET:
        stmt = select(Ticket).where(Ticket.id == resource_id)
        if not role_override:
            stmt = stmt.where(Ticket.user_id == current_user.id)
        record = await db.scalar(stmt)
        if record is not None:
            return record
        exists = await db.scalar(select(Ticket.id).where(Ticket.id == resource_id)) is not None
        await _deny_not_found(
            exists_for_other_user=exists,
            current_user=current_user,
            resource_type=resource_type,
            resource_id=resource_id,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    if resource_type == OwnedResourceType.TICKET_MESSAGE:
        stmt = (
            select(TicketMessage)
            .join(Ticket, TicketMessage.ticket_id == Ticket.id)
            .options(selectinload(TicketMessage.ticket))
            .where(TicketMessage.id == resource_id)
        )
        if not role_override:
            stmt = stmt.where(Ticket.user_id == current_user.id)
        record = await db.scalar(stmt)
        if record is not None:
            return record
        exists = (
            await db.scalar(select(TicketMessage.id).where(TicketMessage.id == resource_id))
            is not None
        )
        await _deny_not_found(
            exists_for_other_user=exists,
            current_user=current_user,
            resource_type=resource_type,
            resource_id=resource_id,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="The requested resource was not found.",
    )


async def get_authorized_order_by_number(
    db: AsyncSession,
    *,
    order_number: str,
    current_user: User,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> Order:
    """Load an Order by order_number strictly scoped to the owning customer."""
    await authorize_roles(
        current_user,
        (RoleName.CUSTOMER,),
        session_factory=session_factory,
        resource_type="order",
        resource_id=order_number,
        request_id=request_id,
        ip_address=ip_address,
    )
    record = await db.scalar(
        select(Order).where(
            Order.order_number == order_number,
            Order.user_id == current_user.id,
        )
    )
    if record is not None:
        return record
    other = await db.scalar(select(Order.id).where(Order.order_number == order_number))
    if other is not None:
        await record_isolated_audit_event(
            session_factory,
            actor_user_id=current_user.id,
            action="authz.ownership_denied",
            resource_type="order",
            resource_id=order_number,
            outcome="denied",
            details_json={"user_role": current_user.role.name, "request_id": request_id},
            ip_address=ip_address,
        )
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="The requested resource was not found.",
    )


async def get_authorized_refund_by_number(
    db: AsyncSession,
    *,
    refund_number: str,
    current_user: User,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> Refund:
    """Load a Refund by refund_number strictly scoped to the owning customer."""
    await authorize_roles(
        current_user,
        (RoleName.CUSTOMER,),
        session_factory=session_factory,
        resource_type="refund",
        resource_id=refund_number,
        request_id=request_id,
        ip_address=ip_address,
    )
    record = await db.scalar(
        select(Refund).where(
            Refund.refund_number == refund_number,
            Refund.user_id == current_user.id,
        )
    )
    if record is not None:
        return record
    other = await db.scalar(select(Refund.id).where(Refund.refund_number == refund_number))
    if other is not None:
        await record_isolated_audit_event(
            session_factory,
            actor_user_id=current_user.id,
            action="authz.ownership_denied",
            resource_type="refund",
            resource_id=refund_number,
            outcome="denied",
            details_json={"user_role": current_user.role.name, "request_id": request_id},
            ip_address=ip_address,
        )
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="The requested resource was not found.",
    )
