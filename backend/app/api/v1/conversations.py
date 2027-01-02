"""Owner-scoped multi-turn conversation memory, AI chat, and feedback endpoints."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.workflow import run_support_agent
from app.core.config import Settings, get_settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.session import get_db
from app.dependencies.authorization import require_customer
from app.models.conversation import Conversation, Feedback, Message
from app.models.user import User
from app.schemas.conversation import (
    ChatMessageRequest,
    ChatTurnResponse,
    ConversationDetailResponse,
    ConversationSummaryResponse,
    FeedbackCreateRequest,
    FeedbackResponse,
    MessageResponse,
    PaginatedConversationsResponse,
)
from app.services.escalation_service import create_or_get_escalation_ticket

router = APIRouter(tags=["conversations"])

_HISTORY_CONTEXT_LIMIT = 10


@router.post(
    "/conversations",
    response_model=ConversationSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    user: Annotated[User, Depends(require_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ConversationSummaryResponse:
    """Start a new isolated support conversation for the authenticated customer."""
    conv = Conversation(user_id=user.id, status="active")
    db.add(conv)
    await db.flush()
    return ConversationSummaryResponse(
        id=conv.id,
        status=conv.status,
        started_at=conv.started_at,
        last_message_at=conv.last_message_at,
        expires_at=conv.expires_at,
    )


@router.get("/conversations", response_model=PaginatedConversationsResponse)
async def list_conversations(
    user: Annotated[User, Depends(require_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PaginatedConversationsResponse:
    """List the authenticated customer's conversations (most recent first)."""
    offset = (page - 1) * page_size
    rows = (
        await db.scalars(
            select(Conversation)
            .where(Conversation.user_id == user.id)
            .order_by(Conversation.last_message_at.desc())
            .offset(offset)
            .limit(page_size + 1)
        )
    ).all()
    has_more = len(rows) > page_size
    items = [
        ConversationSummaryResponse(
            id=c.id,
            status=c.status,
            started_at=c.started_at,
            last_message_at=c.last_message_at,
            expires_at=c.expires_at,
        )
        for c in rows[:page_size]
    ]
    return PaginatedConversationsResponse(
        items=items, page=page, page_size=page_size, has_more=has_more
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation_detail(
    conversation_id: UUID,
    user: Annotated[User, Depends(require_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ConversationDetailResponse:
    """Retrieve full conversation history for the owning customer (404 otherwise)."""
    conv = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user.id
        )
    )
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    rows = (
        await db.execute(
            select(Message, Feedback.rating)
            .outerjoin(Feedback, Feedback.message_id == Message.id)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at.asc())
        )
    ).all()
    return ConversationDetailResponse(
        id=conv.id,
        status=conv.status,
        started_at=conv.started_at,
        last_message_at=conv.last_message_at,
        messages=[
            MessageResponse(
                id=m.id,
                conversation_id=m.conversation_id,
                sender_type=m.sender_type,
                content=m.content,
                citations=m.citations_json,
                feedback_rating=rating,
                created_at=m.created_at,
            )
            for m, rating in rows
        ],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=ChatTurnResponse)
async def send_chat_message(
    conversation_id: UUID,
    payload: ChatMessageRequest,
    request: Request,
    user: Annotated[User, Depends(require_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatTurnResponse:
    """Persist user message, run controlled support agent, and return assistant reply."""
    conv = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user.id
        )
    )
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    chat_limiter: SlidingWindowRateLimiter | None = getattr(
        request.app.state, "chat_rate_limiter", None
    )
    if chat_limiter is not None:
        chat_limiter.check(f"chat:{user.id}")

    if payload.client_message_uuid is not None:
        dup = await db.scalar(
            select(Message).where(Message.client_message_uuid == payload.client_message_uuid)
        )
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate client_message_uuid.",
            )

    history = (
        await db.scalars(
            select(Message.content)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at.desc())
            .limit(_HISTORY_CONTEXT_LIMIT)
        )
    ).all()
    history_chronological = list(reversed(history))

    user_msg = Message(
        conversation_id=conv.id,
        sender_type="customer",
        content=payload.content.strip(),
        client_message_uuid=payload.client_message_uuid,
    )
    db.add(user_msg)
    await db.flush()

    req_id = getattr(request.state, "request_id", None)
    primary_llm = getattr(request.app.state, "llm_primary", None)
    fallback_llm = getattr(request.app.state, "llm_fallback", None)

    outcome = await run_support_agent(
        db=db,
        settings=settings,
        user_id=user.id,
        message=user_msg.content,
        history_messages=history_chronological,
        conversation_id=conv.id,
        request_id=req_id,
        primary_provider=primary_llm,
        fallback_provider=fallback_llm,
    )

    assistant_msg = Message(
        conversation_id=conv.id,
        sender_type="assistant",
        content=outcome.reply,
        citations_json=outcome.citations or None,
    )
    db.add(assistant_msg)
    conv.last_message_at = datetime.now(UTC)

    ticket_id = None
    ticket_number = None
    if outcome.escalate:
        verified_findings = (
            [f"Tool '{outcome.tool_used}' executed: {outcome.reply}"] if outcome.tool_used else []
        )
        actions_taken = [
            f"Ran tool '{outcome.tool_used}'."
            if outcome.tool_used
            else "Assessed customer request.",
            "Escalated conversation to human support; ticket created.",
        ]
        ticket, _ = await create_or_get_escalation_ticket(
            db,
            conversation=conv,
            user=user,
            category=outcome.intent,
            escalation_reason=outcome.escalation_reason or "Escalated by support assistant.",
            priority=outcome.escalation_priority,
            order_id=outcome.related_order_id,
            settings=settings,
            primary_provider=primary_llm,
            fallback_provider=fallback_llm,
            request_id=req_id,
            verified_findings=verified_findings,
            actions_taken=actions_taken,
        )
        ticket_id = ticket.id
        ticket_number = ticket.ticket_number

    await db.flush()
    return ChatTurnResponse(
        conversation_id=conv.id,
        user_message=MessageResponse(
            id=user_msg.id,
            conversation_id=user_msg.conversation_id,
            sender_type=user_msg.sender_type,
            content=user_msg.content,
            citations=None,
            created_at=user_msg.created_at,
        ),
        assistant_message=MessageResponse(
            id=assistant_msg.id,
            conversation_id=assistant_msg.conversation_id,
            sender_type=assistant_msg.sender_type,
            content=assistant_msg.content,
            citations=assistant_msg.citations_json,
            created_at=assistant_msg.created_at,
        ),
        intent=outcome.intent,
        escalated=outcome.escalate,
        ticket_id=ticket_id,
        ticket_number=ticket_number,
        citations=outcome.citations,
    )


@router.post(
    "/messages/{message_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_message_feedback(
    message_id: UUID,
    payload: FeedbackCreateRequest,
    user: Annotated[User, Depends(require_customer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FeedbackResponse:
    """Submit customer feedback rating (1-5) for an assistant message in own conversation."""
    row = (
        await db.execute(
            select(Message, Conversation)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Message.id == message_id, Conversation.user_id == user.id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Message not found.")
    msg, _conv = row
    if msg.sender_type != "assistant":
        raise HTTPException(
            status_code=400, detail="Feedback can only be submitted for assistant messages."
        )
    existing = await db.scalar(select(Feedback).where(Feedback.message_id == msg.id))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Feedback already submitted for this message.")

    fb = Feedback(
        message_id=msg.id,
        user_id=user.id,
        rating=payload.rating,
        comment=payload.comment.strip() if payload.comment else None,
    )
    db.add(fb)
    await db.commit()
    return FeedbackResponse(
        id=fb.id,
        message_id=fb.message_id,
        rating=fb.rating,
        comment=fb.comment,
        created_at=fb.created_at,
    )
