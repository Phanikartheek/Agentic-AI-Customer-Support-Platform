"""Health check response schema."""

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    """Application liveness response model."""

    model_config = ConfigDict(extra="forbid")

    status: str
    service: str
    version: str


class ReadinessResponse(BaseModel):
    """Application and database readiness response model."""

    model_config = ConfigDict(extra="forbid")

    status: str
    service: str
    version: str
    database: str
