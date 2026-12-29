"""Audit logging service for security and compliance events."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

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
    """Persist an audit log record without storing sensitive credentials."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details_json=details_json,
        ip_address=ip_address,
    )
    db.add(entry)
    await db.flush()
