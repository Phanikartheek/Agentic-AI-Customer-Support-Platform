"""Admin analytics, user management, and AI execution monitoring endpoints."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies.authorization import require_admin
from app.models.audit import AIExecutionLog, AuditLog
from app.models.conversation import Conversation, Feedback, Message, Ticket
from app.models.user import Role, User

router = APIRouter(prefix="/admin", tags=["admin"])


class AdminUserItem(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class UserStatusPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool


@router.get("/analytics")
async def get_admin_analytics(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Return real PostgreSQL analytics with explicit denominators."""
    total_conv = int(await db.scalar(select(func.count()).select_from(Conversation)) or 0)
    escalated_conv = int(
        await db.scalar(
            select(func.count()).select_from(Conversation).where(Conversation.status == "escalated")
        )
        or 0
    )
    customer_msgs = int(
        await db.scalar(
            select(func.count()).select_from(Message).where(Message.sender_type == "customer")
        )
        or 0
    )
    open_tickets = int(
        await db.scalar(
            select(func.count())
            .select_from(Ticket)
            .where(Ticket.status.in_(["open", "in_progress"]))
        )
        or 0
    )
    resolved_tickets = int(
        await db.scalar(select(func.count()).select_from(Ticket).where(Ticket.status == "resolved"))
        or 0
    )
    fb_row = (await db.execute(select(func.count(Feedback.id), func.avg(Feedback.rating)))).one()
    fb_count = int(fb_row[0] or 0)
    fb_avg = round(float(fb_row[1]), 2) if fb_row[1] is not None else None

    ai_row = (
        await db.execute(
            select(
                func.count(AIExecutionLog.id),
                func.avg(AIExecutionLog.latency_ms),
                func.sum(case((AIExecutionLog.validation_passed.is_(False), 1), else_=0)),
                func.sum(case((AIExecutionLog.fallback_used.is_(True), 1), else_=0)),
                func.coalesce(func.sum(AIExecutionLog.input_tokens), 0),
                func.coalesce(func.sum(AIExecutionLog.output_tokens), 0),
            )
        )
    ).one()
    ai_total = int(ai_row[0] or 0)
    ai_avg_lat = round(float(ai_row[1]), 2) if ai_row[1] is not None else None
    ai_fail_count = int(ai_row[2] or 0)
    ai_fallback_count = int(ai_row[3] or 0)

    provider_rows = (
        await db.execute(
            select(
                AIExecutionLog.provider,
                func.count(AIExecutionLog.id),
                func.avg(AIExecutionLog.latency_ms),
            ).group_by(AIExecutionLog.provider)
        )
    ).all()

    return {
        "total_conversations": total_conv,
        "escalated_conversations": escalated_conv,
        "escalation_rate": round(escalated_conv / total_conv, 4) if total_conv else None,
        "total_customer_messages": customer_msgs,
        "open_tickets": open_tickets,
        "resolved_tickets": resolved_tickets,
        "feedback_count": fb_count,
        "avg_feedback_rating": fb_avg,
        "total_ai_executions": ai_total,
        "avg_ai_latency_ms": ai_avg_lat,
        "ai_failure_rate": round(ai_fail_count / ai_total, 4) if ai_total else None,
        "fallback_rate": round(ai_fallback_count / ai_total, 4) if ai_total else None,
        "total_input_tokens": int(ai_row[4] or 0),
        "total_output_tokens": int(ai_row[5] or 0),
        "providers": [
            {
                "provider": p,
                "count": int(cnt),
                "avg_latency_ms": round(float(lat), 2) if lat is not None else None,
            }
            for p, cnt, lat in provider_rows
        ],
    }


@router.get("/users", response_model=list[AdminUserItem])
async def list_users(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AdminUserItem]:
    """List users and roles without exposing password hashes."""
    rows = (
        await db.execute(
            select(User, Role.name)
            .join(Role, Role.id == User.role_id)
            .order_by(User.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        AdminUserItem(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=role_name,
            is_active=u.is_active,
            created_at=u.created_at,
        )
        for u, role_name in rows
    ]


@router.patch("/users/{user_id}/status", response_model=AdminUserItem)
async def update_user_status(
    user_id: uuid.UUID,
    payload: UserStatusPatch,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUserItem:
    """Activate or deactivate an account (admin only, audited)."""
    row = (
        await db.execute(
            select(User, Role.name).join(Role, Role.id == User.role_id).where(User.id == user_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found.")
    target, role_name = row
    target.is_active = payload.is_active
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="admin_user_status_update",
            resource_type="user",
            resource_id=str(target.id),
            outcome="success",
            details_json={"is_active": payload.is_active},
        )
    )
    await db.flush()
    return AdminUserItem(
        id=target.id,
        email=target.email,
        full_name=target.full_name,
        role=role_name,
        is_active=target.is_active,
        created_at=target.created_at,
    )


@router.get("/ai-logs")
async def list_ai_logs(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[dict[str, Any]]:
    """Return recent AIExecutionLog records for admin observability."""
    rows = (
        await db.scalars(
            select(AIExecutionLog).order_by(AIExecutionLog.created_at.desc()).limit(limit)
        )
    ).all()
    return [
        {
            "id": str(r.id),
            "prompt_version": r.prompt_version,
            "provider": r.provider,
            "model_id": r.model_id,
            "fallback_used": r.fallback_used,
            "intent": r.intent,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
            "latency_ms": r.latency_ms,
            "validation_passed": r.validation_passed,
            "escalated": r.escalated,
            "error_message": r.error_message,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
