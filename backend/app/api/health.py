"""Root health check router."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


def build_health_response(settings: Settings) -> HealthResponse:
    """Construct the shared application liveness response."""
    return HealthResponse(
        status="healthy",
        service=settings.app_name,
        version=settings.app_version,
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Application liveness check",
    description="Returns application liveness status without checking external dependencies.",
)
async def health_check(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Return application liveness metadata."""
    return build_health_response(settings)
