"""Audit logging service for authentication and authorization events."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.audit import AuditLog


async def record_audit_event(
    db: AsyncSession,
    *,
    action: str,
    resource_type: str,
    outcome: str,
    actor_user_id: uuid.UUID | None = None,
    resource_id: str | None = None,
    details_json: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Persist an audit log record within the provided session."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action[:64],
        resource_type=resource_type[:32],
        resource_id=resource_id[:64] if resource_id is not None else None,
        outcome=outcome[:16],
        details_json=details_json,
        ip_address=ip_address[:45] if ip_address is not None else None,
    )
    db.add(entry)
    await db.flush()


async def record_isolated_audit_event(
    session_factory: async_sessionmaker[AsyncSession] | None,
    *,
    action: str,
    resource_type: str,
    outcome: str,
    actor_user_id: uuid.UUID | None = None,
    resource_id: str | None = None,
    details_json: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Persist an audit log in an independent transaction so denied events survive rollbacks."""
    if session_factory is None:
        return

    async with session_factory() as audit_session:
        try:
            await record_audit_event(
                audit_session,
                action=action,
                resource_type=resource_type,
                outcome=outcome,
                actor_user_id=actor_user_id,
                resource_id=resource_id,
                details_json=details_json,
                ip_address=ip_address,
            )
            await audit_session.commit()
        except Exception:
            await audit_session.rollback()
            raise
