"""Pydantic v2 schemas for conversation memory, chat turns, and feedback."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ConversationSummaryResponse(BaseModel):
    id: uuid.UUID
    status: str
    started_at: datetime
    last_message_at: datetime
    expires_at: datetime


class PaginatedConversationsResponse(BaseModel):
    items: list[ConversationSummaryResponse]
    page: int
    page_size: int
    has_more: bool


class MessageResponse(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    sender_type: str
    content: str
    citations: list[dict[str, Any]] | dict[str, Any] | None = None
    feedback_rating: int | None = None
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    id: uuid.UUID
    status: str
    started_at: datetime
    last_message_at: datetime
    messages: list[MessageResponse]


class ChatMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=2000)
    client_message_uuid: uuid.UUID | None = None


class ChatTurnResponse(BaseModel):
    conversation_id: uuid.UUID
    user_message: MessageResponse
    assistant_message: MessageResponse
    intent: str
    escalated: bool
    ticket_id: uuid.UUID | None = None
    ticket_number: str | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)


class FeedbackCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=1000)


class FeedbackResponse(BaseModel):
    id: uuid.UUID
    message_id: uuid.UUID
    rating: int
    comment: str | None
    created_at: datetime
