"""Authentication service for registration, login, and current-user resolution."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password_async,
    verify_dummy_password_async,
    verify_password_async,
)
from app.models.user import Role, User
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserSummary,
)
from app.services.audit_service import record_audit_event, record_isolated_audit_event
from app.services.authorization_service import ensure_reference_roles


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def to_user_summary(user: User) -> UserSummary:
    """Map a User ORM instance (with loaded role) to public UserSummary schema."""
    return UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.name,
        is_active=user.is_active,
        created_at=user.created_at,
    )


async def get_or_create_customer_role(db: AsyncSession) -> Role:
    """Fetch the default 'customer' role, initializing reference roles idempotently."""
    roles = await ensure_reference_roles(db)
    role = roles.get("customer")
    if role is None:
        raise RuntimeError("Failed to resolve default customer role.")
    return role


def _is_duplicate_email_error(exc: IntegrityError) -> bool:
    """Return True only when IntegrityError is caused by unique email constraint."""
    orig = exc.orig
    constraint_name = getattr(orig, "constraint_name", None)
    if not constraint_name and getattr(orig, "__cause__", None) is not None:
        constraint_name = getattr(orig.__cause__, "constraint_name", None)
    if constraint_name == "uq_users_email":
        return True
    return "uq_users_email" in str(exc)


async def register_customer(
    db: AsyncSession,
    payload: RegisterRequest,
    *,
    ip_address: str | None = None,
) -> UserSummary:
    """Register a new customer account with Argon2 password hashing and audit logging."""
    normalized_email = _normalize_email(payload.email)
    existing = await db.scalar(select(User.id).where(User.email == normalized_email))
    if existing is not None:
        await record_audit_event(
            db,
            action="auth.register",
            resource_type="user",
            outcome="denied",
            details_json={"reason": "duplicate_email"},
            ip_address=ip_address,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    customer_role = await get_or_create_customer_role(db)
    password_hash = await hash_password_async(payload.password)
    user = User(
        role_id=customer_role.id,
        email=normalized_email,
        password_hash=password_hash,
        full_name=payload.full_name,
        is_active=True,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if _is_duplicate_email_error(exc):
            await record_audit_event(
                db,
                action="auth.register",
                resource_type="user",
                outcome="denied",
                details_json={"reason": "duplicate_email"},
                ip_address=ip_address,
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            ) from exc
        raise

    await db.refresh(user, attribute_names=["role"])

    await record_audit_event(
        db,
        actor_user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        outcome="success",
        details_json={"role": customer_role.name},
        ip_address=ip_address,
    )
    return to_user_summary(user)


async def authenticate_user(
    db: AsyncSession,
    payload: LoginRequest,
    settings: Settings,
    *,
    ip_address: str | None = None,
) -> TokenResponse:
    """Verify credentials, issue JWT access token, and record audit event."""
    normalized_email = _normalize_email(payload.email)
    user = await db.scalar(
        select(User).options(selectinload(User.role)).where(User.email == normalized_email)
    )

    if user is None:
        await verify_dummy_password_async(payload.password)
        await record_audit_event(
            db,
            action="auth.login",
            resource_type="user",
            outcome="denied",
            details_json={"reason": "invalid_credentials"},
            ip_address=ip_address,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not await verify_password_async(payload.password, user.password_hash):
        await record_audit_event(
            db,
            actor_user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            outcome="denied",
            details_json={"reason": "invalid_credentials"},
            ip_address=ip_address,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        await record_audit_event(
            db,
            actor_user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            outcome="denied",
            details_json={"reason": "inactive_account"},
            ip_address=ip_address,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    token, expires_in = create_access_token(
        subject=str(user.id),
        role=user.role.name,
        settings=settings,
    )
    await record_audit_event(
        db,
        actor_user_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        outcome="success",
        ip_address=ip_address,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        user=to_user_summary(user),
    )


async def get_user_from_token(
    db: AsyncSession,
    token: str,
    settings: Settings,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> User:
    """Decode JWT token and load the corresponding active User."""
    payload = decode_access_token(token, settings)
    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token subject.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = await db.scalar(select(User).options(selectinload(User.role)).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        await record_isolated_audit_event(
            session_factory,
            actor_user_id=user.id,
            action="authz.inactive_account_rejected",
            resource_type="user",
            resource_id=str(user.id),
            outcome="denied",
            details_json={"request_id": request_id},
            ip_address=ip_address,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )
    return user
