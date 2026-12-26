"""API v1 health check router."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.health import build_health_response
from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="API v1 liveness check",
    description="Returns application liveness status for /api/v1.",
)
async def v1_health_check(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Return application liveness metadata for API v1."""
    return build_health_response(settings)
