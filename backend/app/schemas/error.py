"""Standardized error response schemas."""

from pydantic import BaseModel, ConfigDict


class ErrorDetail(BaseModel):
    """Structured error payload without stack traces or secrets."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    request_id: str | None = None


class ErrorResponse(BaseModel):
    """Top-level error envelope."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail
