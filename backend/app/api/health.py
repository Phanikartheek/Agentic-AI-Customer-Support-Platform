"""Root health check router."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.db.session import check_db_health
from app.schemas.health import HealthResponse, ReadinessResponse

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


async def build_readiness_response(request: Request, settings: Settings) -> JSONResponse:
    """Execute lightweight database readiness check and return 200 or 503."""
    engine = getattr(request.app.state, "db_engine", None)
    is_ready = await check_db_health(engine)
    payload = ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        service=settings.app_name,
        version=settings.app_version,
        database="connected" if is_ready else "unavailable",
    )
    status_code = status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=status_code, content=payload.model_dump())


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Application readiness check",
    description="Verifies database connectivity using a lightweight SELECT 1 query.",
)
async def readiness_check(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> JSONResponse:
    """Return database readiness status."""
    return await build_readiness_response(request, settings)
