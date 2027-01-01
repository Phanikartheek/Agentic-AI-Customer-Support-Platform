"""Automated tests for authentication, JWT, audit logging, rate limiting, and Swagger."""

import asyncio
import time
import uuid
from collections.abc import AsyncGenerator

import httpx
import jwt
import pytest
import pytest_asyncio
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password_async,
    verify_password_async,
)
from app.db.session import create_db_engine, create_session_factory
from app.main import create_app
from app.models.audit import AuditLog
from app.models.user import Role, User
from app.services.auth_service import _is_duplicate_email_error
from tests.test_database import _get_admin_db_url, _run_alembic, disposable_database

pytestmark = pytest.mark.postgres


@pytest_asyncio.fixture(scope="module")
async def auth_app_env() -> AsyncGenerator[tuple[Settings, str]]:
    """Provision an isolated disposable DB with migrations for auth API tests."""
    admin_dsn = _get_admin_db_url()
    async with disposable_database(admin_dsn) as (_, db_url):
        await asyncio.to_thread(_run_alembic, db_url, "upgrade", "head")
        settings = Settings(
            _env_file=None,
            app_env="test",
            app_debug=False,
            database_url=db_url,
            jwt_secret_key="synthetic-test-jwt-secret-key-at-least-32-chars",
            jwt_algorithm="HS256",
            jwt_access_token_expire_minutes=60,
            auth_rate_limit_requests=10,
            auth_rate_limit_window_seconds=60,
        )
        yield settings, db_url


def test_register_login_and_me_flow_with_audit_logs(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify /register -> /login -> /me flow, Argon2 hashing, JWT, and audit_logs."""
    settings, db_url = auth_app_env
    app = create_app(settings=settings)

    with TestClient(app) as client:
        # 1. Register customer
        reg_resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "Maya.Auth@ShopEase.synthetic",
                "password": "SyntheticPass123",
                "full_name": "  Maya Shopper  ",
            },
        )
        assert reg_resp.status_code == 201
        reg_data = reg_resp.json()
        assert reg_data["user"]["email"] == "maya.auth@shopease.synthetic"
        assert reg_data["user"]["full_name"] == "Maya Shopper"
        assert reg_data["user"]["role"] == "customer"
        assert reg_data["user"]["is_active"] is True
        assert "password_hash" not in reg_data["user"]
        user_id = reg_data["user"]["id"]

        # 2. Duplicate registration returns 409 Conflict
        dup_resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "maya.auth@shopease.synthetic",
                "password": "SyntheticPass123",
                "full_name": "Maya Duplicate",
            },
        )
        assert dup_resp.status_code == 409

        # 3. Login returns JWT token
        login_resp = client.post(
            "/api/v1/auth/login",
            json={
                "email": "maya.auth@shopease.synthetic",
                "password": "SyntheticPass123",
            },
        )
        assert login_resp.status_code == 200
        login_data = login_resp.json()
        assert login_data["token_type"] == "bearer"
        assert login_data["expires_in"] == 3600
        assert login_data["user"]["id"] == user_id
        token = login_data["access_token"]

        # 4. GET /api/v1/auth/me with Bearer token returns profile
        me_resp = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["email"] == "maya.auth@shopease.synthetic"
        assert me_resp.json()["role"] == "customer"

    # 5. Verify Argon2 hash & audit logs in DB
    async def _verify_db() -> None:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                db_user = await session.scalar(
                    select(User).where(User.email == "maya.auth@shopease.synthetic")
                )
                assert db_user is not None
                assert db_user.password_hash.startswith("$argon2")

                audits = (
                    await session.scalars(select(AuditLog).order_by(AuditLog.created_at.asc()))
                ).all()
                actions = [(a.action, a.outcome) for a in audits]
                assert ("auth.register", "success") in actions
                assert ("auth.register", "denied") in actions
                assert ("auth.login", "success") in actions
        finally:
            await engine.dispose()

    asyncio.run(_verify_db())


def test_login_invalid_credentials_and_protected_me_failures(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify 401 + WWW-Authenticate on bad credentials, missing token, bad/expired JWT."""
    settings, _ = auth_app_env
    app = create_app(settings=settings)

    with TestClient(app) as client:
        # Wrong password
        bad_login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "maya.auth@shopease.synthetic",
                "password": "WrongPassword999",
            },
        )
        assert bad_login.status_code == 401
        assert bad_login.headers.get("WWW-Authenticate") == "Bearer"

        # Non-existent user
        missing_login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "nobody@shopease.synthetic",
                "password": "WrongPassword999",
            },
        )
        assert missing_login.status_code == 401
        assert missing_login.headers.get("WWW-Authenticate") == "Bearer"

        # Missing Authorization header on /auth/me
        no_auth = client.get("/api/v1/auth/me")
        assert no_auth.status_code == 401
        assert no_auth.headers.get("WWW-Authenticate") == "Bearer"

        # Malformed token on /auth/me
        bad_tok = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer not.a.valid.jwt"},
        )
        assert bad_tok.status_code == 401
        assert bad_tok.headers.get("WWW-Authenticate") == "Bearer"

        # Expired token on /auth/me
        expired_token, _ = create_access_token(
            subject="00000000-0000-0000-0000-000000000001",
            role="customer",
            settings=settings,
            expires_minutes=-5,
        )
        exp_resp = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert exp_resp.status_code == 401
        assert exp_resp.headers.get("WWW-Authenticate") == "Bearer"

    async def _verify_denied_login_audit() -> None:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                denied = (
                    await session.scalars(
                        select(AuditLog).where(
                            AuditLog.action == "auth.login",
                            AuditLog.outcome == "denied",
                        )
                    )
                ).all()
                assert len(denied) >= 2
        finally:
            await engine.dispose()

    asyncio.run(_verify_denied_login_audit())


def test_weak_password_validation_and_swagger_bearer_schema(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify weak passwords fail 422 and OpenAPI exposes HTTPBearer security scheme."""
    settings, _ = auth_app_env
    app = create_app(settings=settings)

    with TestClient(app) as client:
        weak_resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "weak@shopease.synthetic",
                "password": "onlyletters",
                "full_name": "Weak Pass",
            },
        )
        assert weak_resp.status_code == 422

        openapi = client.get("/openapi.json").json()
        schemes = openapi["components"]["securitySchemes"]
        assert "HTTPBearer" in schemes
        assert schemes["HTTPBearer"]["scheme"] == "bearer"


def test_auth_rate_limiting_returns_429_with_retry_after(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify sliding-window rate limiter blocks excessive auth requests with 429."""
    base_settings, db_url = auth_app_env
    tight_settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=db_url,
        jwt_secret_key=base_settings.jwt_secret_key,
        auth_rate_limit_requests=2,
        auth_rate_limit_window_seconds=60,
    )
    app = create_app(settings=tight_settings)

    with TestClient(app) as client:
        for _ in range(2):
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": "nobody@shopease.synthetic", "password": "Password123"},
            )
            assert resp.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@shopease.synthetic", "password": "Password123"},
        )
        assert blocked.status_code == 429
        assert int(blocked.headers.get("Retry-After", "0")) >= 1


def test_production_rejects_weak_jwt_secret() -> None:
    """Verify production startup rejects missing or placeholder JWT_SECRET_KEY."""
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            app_debug=False,
            jwt_secret_key="replace_with_long_random_secret_key",
        )


def test_register_rejects_privileged_role_field(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify public /register rejects extra 'role' or 'role_id' fields with 422."""
    settings, _ = auth_app_env
    app = create_app(settings=settings)

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": "priv.attempt@shopease.synthetic",
                "password": "SyntheticPass123",
                "full_name": "Privilege Attempt",
                "role": "admin",
            },
        )
        assert resp.status_code == 422
        assert "admin" not in resp.text


def test_me_enforces_live_db_status_and_role(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify /auth/me reads live is_active and role from PostgreSQL on every request."""
    settings, _ = auth_app_env
    app = create_app(settings=settings)

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": "live.check@shopease.synthetic",
                "password": "SyntheticPass123",
                "full_name": "Live Check",
            },
        )
        assert reg.status_code == 201

        login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "live.check@shopease.synthetic",
                "password": "SyntheticPass123",
            },
        )
        assert login.status_code == 200
        token = login.json()["access_token"]

    async def _mutate_user(make_inactive: bool, new_role_name: str | None = None) -> None:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                user = await session.scalar(
                    select(User).where(User.email == "live.check@shopease.synthetic")
                )
                assert user is not None
                user.is_active = not make_inactive
                if new_role_name:
                    role = await session.scalar(select(Role).where(Role.name == new_role_name))
                    if role is None:
                        role = Role(name=new_role_name, description="Audit test role")
                        session.add(role)
                        await session.flush()
                    user.role_id = role.id
                await session.commit()
        finally:
            await engine.dispose()

    # Change role in DB: /auth/me must reflect DB role, not stale JWT role
    asyncio.run(_mutate_user(make_inactive=False, new_role_name="agent"))
    with TestClient(app) as client:
        me_agent = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me_agent.status_code == 200
        assert me_agent.json()["role"] == "agent"

    # Deactivate user in DB: /auth/me must reject with 403 even with valid unexpired JWT
    asyncio.run(_mutate_user(make_inactive=True))
    with TestClient(app) as client:
        me_inactive = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me_inactive.status_code == 403

        login_inactive = client.post(
            "/api/v1/auth/login",
            json={
                "email": "live.check@shopease.synthetic",
                "password": "SyntheticPass123",
            },
        )
        assert login_inactive.status_code == 403


@pytest.mark.asyncio
async def test_concurrent_duplicate_registrations_and_audit_persistence(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify concurrent duplicate registrations yield one 201, four 409s, and audit logs."""
    settings, _ = auth_app_env
    app = create_app(settings=settings)
    target_email = f"race_{uuid.uuid4().hex[:8]}@shopease.synthetic"

    engine = create_db_engine(settings)
    app.state.db_engine = engine
    app.state.db_session_factory = create_session_factory(engine)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            responses = await asyncio.gather(
                *(
                    ac.post(
                        "/api/v1/auth/register",
                        json={
                            "email": target_email,
                            "password": "SyntheticPass123",
                            "full_name": "Race User",
                        },
                    )
                    for _ in range(5)
                )
            )
        statuses = sorted(r.status_code for r in responses)
        assert statuses == [201, 409, 409, 409, 409]

        factory = create_session_factory(engine)
        async with factory() as session:
            denied_count = len(
                (
                    await session.scalars(
                        select(AuditLog).where(
                            AuditLog.action == "auth.register",
                            AuditLog.outcome == "denied",
                        )
                    )
                ).all()
            )
            assert denied_count >= 4
    finally:
        await engine.dispose()

    # Unrelated IntegrityError must not be misclassified as duplicate email
    unrelated_err = IntegrityError("stmt", {}, Exception("fk_users_role_id_roles"))
    assert _is_duplicate_email_error(unrelated_err) is False


@pytest.mark.asyncio
async def test_async_password_hashing_does_not_block_event_loop() -> None:
    """Verify Argon2 hashing runs in executor without stalling concurrent event-loop ticks."""
    ticks = 0
    stop = False

    async def _ticker() -> None:
        nonlocal ticks
        while not stop:
            ticks += 1
            await asyncio.sleep(0.005)

    ticker_task = asyncio.create_task(_ticker())
    try:
        hashed = await hash_password_async("SyntheticPass123")
        assert await verify_password_async("SyntheticPass123", hashed) is True
    finally:
        stop = True
        await ticker_task

    assert ticks >= 1


@pytest.mark.asyncio
async def test_malformed_stored_password_hash_returns_401_safely(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify malformed DB password hashes fail verification cleanly without 500."""
    assert await verify_password_async("SyntheticPass123", "malformed-not-argon2") is False

    settings, _ = auth_app_env
    app = create_app(settings=settings)
    email = f"malformed_{uuid.uuid4().hex[:8]}@shopease.synthetic"

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "SyntheticPass123", "full_name": "Bad Hash"},
        )
        assert reg.status_code == 201

    engine = create_db_engine(settings)
    try:
        factory = create_session_factory(engine)
        async with factory() as session:
            user = await session.scalar(select(User).where(User.email == email))
            assert user is not None
            user.password_hash = "corrupted_hash_string"
            await session.commit()
    finally:
        await engine.dispose()

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "SyntheticPass123"},
        )
        assert resp.status_code == 401
        assert "corrupted_hash_string" not in resp.text


def test_jwt_requires_all_documented_claims_and_login_min_password(
    auth_app_env: tuple[Settings, str],
) -> None:
    """Verify JWT rejects tokens missing role/jti and /login rejects <8 char passwords."""
    settings, _ = auth_app_env
    now = int(time.time())

    assert settings.jwt_secret_key is not None
    missing_role = jwt.encode(
        {"sub": str(uuid.uuid4()), "iat": now, "exp": now + 300, "jti": str(uuid.uuid4())},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    missing_jti = jwt.encode(
        {"sub": str(uuid.uuid4()), "iat": now, "exp": now + 300, "role": "customer"},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    for bad_token in (missing_role, missing_jti):
        with pytest.raises(HTTPException) as exc_info:
            decode_access_token(bad_token, settings)
        assert exc_info.value.status_code == 401

    app = create_app(settings=settings)
    with TestClient(app) as client:
        short_pw = client.post(
            "/api/v1/auth/login",
            json={"email": "someone@shopease.synthetic", "password": "short"},
        )
        assert short_pw.status_code == 422


def test_rate_limiter_evicts_expired_buckets() -> None:
    """Verify expired IP buckets are cleaned up so memory does not grow indefinitely."""
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=1)
    limiter.check("auth.login:10.0.0.1")
    limiter.check("auth.login:10.0.0.2")
    assert limiter.active_bucket_count == 2

    removed = limiter.cleanup_expired(now=time.monotonic() + 2.0)
    assert removed == 2
    assert limiter.active_bucket_count == 0
