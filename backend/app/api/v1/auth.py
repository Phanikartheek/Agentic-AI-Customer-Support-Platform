"""Authentication API endpoints (register, login, me)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.rate_limit import SlidingWindowRateLimiter, get_client_ip
from app.core.security import bearer_scheme
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
    UserSummary,
)
from app.services.auth_service import (
    authenticate_user,
    get_user_from_token,
    register_customer,
    to_user_summary,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _enforce_auth_rate_limit(request: Request, route_key: str) -> None:
    limiter: SlidingWindowRateLimiter | None = getattr(request.app.state, "auth_rate_limiter", None)
    if limiter is not None:
        client_ip = get_client_ip(request)
        limiter.check(f"{route_key}:{client_ip}")


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """FastAPI dependency validating Bearer JWT and returning the active User."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await get_user_from_token(
        db,
        credentials.credentials,
        settings,
        session_factory=getattr(request.app.state, "db_session_factory", None),
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
    )


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a customer account",
)
async def register(
    request: Request,
    payload: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RegisterResponse:
    """Create a new synthetic customer account."""
    _enforce_auth_rate_limit(request, "auth.register")
    user_summary = await register_customer(db, payload, ip_address=get_client_ip(request))
    return RegisterResponse(user=user_summary)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate and obtain JWT access token",
)
async def login(
    request: Request,
    payload: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Authenticate user credentials and return a signed JWT access token."""
    _enforce_auth_rate_limit(request, "auth.login")
    return await authenticate_user(db, payload, settings, ip_address=get_client_ip(request))


@router.get(
    "/me",
    response_model=UserSummary,
    status_code=status.HTTP_200_OK,
    summary="Get current authenticated customer profile",
)
async def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserSummary:
    """Return profile metadata for the currently authenticated user."""
    return to_user_summary(current_user)
