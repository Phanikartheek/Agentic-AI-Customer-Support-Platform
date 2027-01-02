"""Pydantic v2 request and response schemas for commerce and ticket APIs."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints

BodyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ReturnCheckRequest(BaseModel):
    """Request payload for deterministic return eligibility check."""

    model_config = ConfigDict(extra="forbid")

    order_item_id: UUID
    is_damaged: StrictBool


class TicketReplyRequest(BaseModel):
    """Request payload for posting a reply to a support ticket."""

    model_config = ConfigDict(extra="forbid")

    content: BodyText


class TicketResolutionRequest(BaseModel):
    """Request payload for resolving a support ticket."""

    model_config = ConfigDict(extra="forbid")

    resolution_note: BodyText


class OrderTrackingResponse(BaseModel):
    """Order tracking summary."""

    model_config = ConfigDict(extra="forbid")

    order_number: str
    status: str
    carrier: str | None
    tracking_number: str | None
    ordered_at: datetime
    estimated_delivery_at: datetime | None
    delivered_at: datetime | None


class OrderItemView(BaseModel):
    """Line item summary inside an order detail response."""

    model_config = ConfigDict(extra="forbid")

    order_item_id: UUID
    name: str
    quantity: int
    category: str


class OrderDetailResponse(OrderTrackingResponse):
    """Order tracking details including line items."""

    items: list[OrderItemView]


class PaginatedOrdersResponse(BaseModel):
    """Paginated customer orders list."""

    model_config = ConfigDict(extra="forbid")

    page: int
    page_size: int
    has_more: bool
    items: list[OrderTrackingResponse]


class ReturnCheckResponse(BaseModel):
    """Deterministic return eligibility result."""

    model_config = ConfigDict(extra="forbid")

    order_number: str
    category: str
    window_days: int
    days_since_delivery: int | None
    eligible: bool
    requires_human_review: bool
    reason: str


class RefundStatusResponse(BaseModel):
    """Refund status and deterministic 5-7 business-day settlement ETA."""

    model_config = ConfigDict(extra="forbid")

    refund_number: str
    status: str
    amount: Decimal
    approved_at: datetime | None
    expected_settlement_at: datetime | None
    eta_from: datetime | None
    eta_to: datetime | None


class TicketSummaryResponse(BaseModel):
    """Support ticket summary."""

    model_config = ConfigDict(extra="forbid")

    ticket_id: UUID
    ticket_number: str
    category: str
    status: str
    priority: str
    created_at: datetime
    resolved_at: datetime | None


class PaginatedTicketsResponse(BaseModel):
    """Paginated support tickets list."""

    model_config = ConfigDict(extra="forbid")

    page: int
    page_size: int
    has_more: bool
    items: list[TicketSummaryResponse]


class TicketMessageResponse(BaseModel):
    """Message inside a support ticket thread."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    content: str
    sender_role: str
    created_at: datetime


class CustomerTicketDetailResponse(TicketSummaryResponse):
    """Customer-facing ticket view excluding internal AI escalation summary."""

    replies: list[TicketMessageResponse]


class TicketDetailResponse(CustomerTicketDetailResponse):
    """Staff ticket view including internal AI summary and chronological replies."""

    ai_summary: str
