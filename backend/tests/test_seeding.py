"""Automated tests for reproducible synthetic data generation and seeding."""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import create_db_engine, create_session_factory
from app.main import create_app
from app.models.commerce import Order
from app.models.user import User
from app.seeding.config import SeedConfig, SeedProfile
from app.seeding.products import generate_products
from app.seeding.runner import run_seed
from app.seeding.users import (
    DEMO_ADMIN_EMAIL,
    DEMO_AGENT_EMAIL,
    DEMO_CUSTOMER_A_EMAIL,
    DEMO_CUSTOMER_B_EMAIL,
)
from app.services.authorization_service import ensure_reference_roles
from tests.test_database import _get_admin_db_url, _run_alembic, disposable_database

pytestmark = pytest.mark.postgres


def _make_seed_config(profile: SeedProfile = SeedProfile.SMALL, seed: int = 42) -> SeedConfig:
    return SeedConfig(
        profile=profile,
        seed=seed,
        demo_customer_password="SyntheticDemoCust123",
        demo_agent_password="SyntheticDemoAgent123",
        demo_admin_password="SyntheticDemoAdmin123",
    )


@pytest_asyncio.fixture(scope="module")
async def seeded_env() -> AsyncGenerator[tuple[Settings, str]]:
    """Provision an isolated disposable DB with migrations for seeding tests."""
    admin_dsn = _get_admin_db_url()
    async with disposable_database(admin_dsn) as (_, db_url):
        await asyncio.to_thread(_run_alembic, db_url, "upgrade", "head")
        settings = Settings(
            _env_file=None,
            app_env="test",
            app_debug=False,
            database_url=db_url,
            jwt_secret_key="synthetic-seed-test-jwt-secret-key-at-least-32-chars",
        )
        yield settings, db_url


def test_deterministic_generation_with_same_seed() -> None:
    """Verify identical seed produces identical products and SKUs."""
    cfg = _make_seed_config(SeedProfile.SMALL, seed=42)
    p1 = generate_products(cfg)
    p2 = generate_products(cfg)
    assert p1 == p2


def test_production_environment_is_rejected() -> None:
    """Verify seeding refuses to execute when APP_ENV=production or DB name is prod."""
    cfg = _make_seed_config(SeedProfile.SMALL)
    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        app_debug=False,
        jwt_secret_key="synthetic-prod-jwt-secret-key-at-least-32-chars",
        database_url="postgresql+asyncpg://u:p@localhost:5433/supportiq",
    )
    with pytest.raises(RuntimeError, match="APP_ENV='production'"):
        asyncio.run(run_seed(prod_settings, cfg, dry_run=True))

    prod_db_settings = Settings(
        _env_file=None,
        app_env="local",
        database_url="postgresql+asyncpg://u:p@localhost:5433/supportiq_production",
    )
    with pytest.raises(RuntimeError, match="production-named"):
        asyncio.run(run_seed(prod_db_settings, cfg, dry_run=True))


def test_dry_run_and_idempotent_small_seeding_preserves_existing_data(
    seeded_env: tuple[Settings, str],
) -> None:
    """Verify dry-run, small seeding, idempotent re-run, and manual data preservation."""
    settings, _ = seeded_env
    cfg = _make_seed_config(SeedProfile.SMALL, seed=42)

    # 1. Dry-run validates in memory without inserting rows
    dry_report = asyncio.run(run_seed(settings, cfg, dry_run=True))
    assert dry_report.dry_run is True
    assert dry_report.quality_report.passed is True
    assert dry_report.quality_report.counts["orders"] == 40

    # 2. Insert a pre-existing manual customer + order that must be preserved
    manual_email = f"manual_{uuid.uuid4().hex[:6]}@shopease.synthetic"
    manual_order_num = f"ORD-MANUAL-{uuid.uuid4().hex[:6]}"

    async def _insert_manual_data() -> None:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                roles = await ensure_reference_roles(session)
                u = User(
                    role_id=roles["customer"].id,
                    email=manual_email,
                    password_hash=hash_password("ManualPass123"),
                    full_name="Manual User",
                )
                session.add(u)
                await session.flush()
                o = Order(
                    order_number=manual_order_num,
                    user_id=u.id,
                    status="processing",
                    total_amount=Decimal("250.00"),
                )
                session.add(o)
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(_insert_manual_data())

    # 3. First real seed
    report1 = asyncio.run(run_seed(settings, cfg))
    assert report1.quality_report.passed is True
    assert report1.quality_report.counts["users"] == 25  # 24 seeded + 1 manual
    assert report1.quality_report.counts["orders"] == 41  # 40 seeded + 1 manual

    # 4. Second real seed (idempotent: exact same counts, no duplicates)
    report2 = asyncio.run(run_seed(settings, cfg))
    assert report2.quality_report.passed is True
    assert report2.quality_report.counts == report1.quality_report.counts

    # 5. Validate-only mode
    val_report = asyncio.run(run_seed(settings, cfg, validate_only=True))
    assert val_report.validate_only is True
    assert val_report.quality_report.passed is True

    # 6. Verify manual record survived & demo accounts can authenticate with correct roles
    async def _check_manual() -> None:
        engine = create_db_engine(settings)
        try:
            factory = create_session_factory(engine)
            async with factory() as session:
                found = await session.scalar(
                    select(Order).where(Order.order_number == manual_order_num)
                )
                assert found is not None
        finally:
            await engine.dispose()

    asyncio.run(_check_manual())

    app = create_app(settings=settings)
    with TestClient(app) as client:
        for email, pw, expected_role in (
            (DEMO_CUSTOMER_A_EMAIL, cfg.demo_customer_password, "customer"),
            (DEMO_CUSTOMER_B_EMAIL, cfg.demo_customer_password, "customer"),
            (DEMO_AGENT_EMAIL, cfg.demo_agent_password, "agent"),
            (DEMO_ADMIN_EMAIL, cfg.demo_admin_password, "admin"),
        ):
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": pw},
            )
            assert login_resp.status_code == 200
            token = login_resp.json()["access_token"]
            me_resp = client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert me_resp.status_code == 200
            assert me_resp.json()["role"] == expected_role
