"""User and RBAC ORM models (roles, users)."""

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.audit import AuditLog
    from app.models.commerce import Order, Refund
    from app.models.conversation import Conversation, Feedback, Ticket, TicketMessage
    from app.models.knowledge import Document


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Role(Base):
    """RBAC role definition (customer, agent, admin)."""

    __tablename__ = "roles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    users: Mapped[list["User"]] = relationship(back_populates="role")


class User(Base):
    """Synthetic customer, agent, and admin account."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    role: Mapped["Role"] = relationship(back_populates="users")
    orders: Mapped[list["Order"]] = relationship(back_populates="user")
    refunds: Mapped[list["Refund"]] = relationship(
        back_populates="user", foreign_keys="Refund.user_id"
    )
    approved_refunds: Mapped[list["Refund"]] = relationship(
        back_populates="approved_by_agent", foreign_keys="Refund.approved_by_agent_id"
    )
    conversations: Mapped[list["Conversation"]] = relationship(back_populates="user")
    tickets: Mapped[list["Ticket"]] = relationship(
        back_populates="user", foreign_keys="Ticket.user_id"
    )
    assigned_tickets: Mapped[list["Ticket"]] = relationship(
        back_populates="assigned_agent", foreign_keys="Ticket.assigned_agent_id"
    )
    ticket_messages: Mapped[list["TicketMessage"]] = relationship(back_populates="sender")
    uploaded_documents: Mapped[list["Document"]] = relationship(back_populates="uploader")
    feedback_items: Mapped[list["Feedback"]] = relationship(back_populates="user")
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="actor_user")
