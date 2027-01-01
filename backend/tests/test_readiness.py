"""Tests for database readiness endpoints and failure handling."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app


def test_readiness_returns_503_when_db_unconfigured() -> None:
    """Verify /health/ready returns 503 when DATABASE_URL is absent while /health stays 200."""
    settings = Settings(_env_file=None, app_env="test", database_url=None)
    app = create_app(settings=settings)

    with TestClient(app) as client:
        liveness = client.get("/health")
        assert liveness.status_code == 200

        ready = client.get("/health/ready")
        assert ready.status_code == 503
        assert ready.json() == {
            "status": "not_ready",
            "service": "SupportIQ",
            "version": "0.1.0",
            "database": "unavailable",
        }


def test_readiness_returns_503_on_unreachable_db_without_exposing_credentials() -> None:
    """Verify unreachable DB returns 503 and never leaks connection string or password."""
    bad_dsn = "postgresql+asyncpg://supportiq:super_secret_pw_999@127.0.0.1:59999/nope"
    settings = Settings(_env_file=None, app_env="test", database_url=bad_dsn)
    app = create_app(settings=settings)

    with TestClient(app) as client:
        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 503
        assert "super_secret_pw_999" not in ready.text
        assert "59999" not in ready.text
        assert ready.json()["database"] == "unavailable"


@pytest.mark.postgres
def test_readiness_returns_200_with_live_database() -> None:
    """Verify /health/ready and /api/v1/health/ready return 200 against live PostgreSQL."""
    settings = get_settings()
    if not settings.database_url:
        pytest.fail("DATABASE_URL must be configured in .env for readiness test.")

    app = create_app(settings=settings)
    with TestClient(app) as client:
        r1 = client.get("/health/ready")
        r2 = client.get("/api/v1/health/ready")
        expected = {
            "status": "ready",
            "service": settings.app_name,
            "version": settings.app_version,
            "database": "connected",
        }
        assert r1.status_code == 200
        assert r1.json() == expected
        assert r2.status_code == 200
        assert r2.json() == expected
