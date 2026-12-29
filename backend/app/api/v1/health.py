"""API v1 health check router."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.api.health import build_health_response, build_readiness_response
from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse, ReadinessResponse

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


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="API v1 readiness check",
    description="Verifies database connectivity for /api/v1 using SELECT 1.",
)
async def v1_readiness_check(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> JSONResponse:
    """Return database readiness status for API v1."""
    return await build_readiness_response(request, settings)
