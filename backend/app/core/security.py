"""Password hashing and JWT token generation/validation utilities."""

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import HTTPException, status
from fastapi.security import HTTPBearer
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from app.core.config import Settings

password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)

# Bounded thread pool keeps CPU-heavy Argon2 operations off the asyncio event loop.
_PASSWORD_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="supportiq-pwd")

# Pre-computed Argon2 hash used to equalize login timing when email does not exist.
_DUMMY_HASH = password_hasher.hash("dummy-timing-equalizer-value")


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2id hash, handling malformed hashes safely."""
    if not hashed_password or not isinstance(hashed_password, str):
        return False
    try:
        return password_hasher.verify(plain_password, hashed_password)
    except (UnknownHashError, ValueError, TypeError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Run constant-cost verification when a user account is not found."""
    verify_password(plain_password, _DUMMY_HASH)


async def hash_password_async(password: str) -> str:
    """Hash a password in the bounded thread pool without blocking the event loop."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_PASSWORD_EXECUTOR, hash_password, password)


async def verify_password_async(plain_password: str, hashed_password: str) -> bool:
    """Verify a password in the bounded thread pool without blocking the event loop."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        _PASSWORD_EXECUTOR, verify_password, plain_password, hashed_password
    )


async def verify_dummy_password_async(plain_password: str) -> None:
    """Run dummy password verification in the bounded thread pool."""
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(_PASSWORD_EXECUTOR, verify_dummy_password, plain_password)


def create_access_token(
    *,
    subject: str,
    role: str,
    settings: Settings,
    expires_minutes: int | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token and return (token, expires_in_seconds)."""
    if not settings.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured.")

    ttl_minutes = expires_minutes or settings.jwt_access_token_expire_minutes
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=ttl_minutes)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, ttl_minutes * 60


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Validate and decode a signed JWT access token requiring sub, exp, iat, role, and jti."""
    if not settings.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured.")

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat", "role", "jti"]},
        )
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    for claim in ("sub", "role", "jti"):
        val = payload.get(claim)
        if not isinstance(val, str) or not val.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid authentication token {claim}.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    return payload
