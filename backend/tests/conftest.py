"""Shared pytest fixtures for SupportIQ backend tests."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test settings with debug disabled."""
    return Settings(
        app_name="SupportIQ",
        app_env="test",
        app_version="0.1.0",
        app_debug=False,
        log_level="INFO",
        cors_origins=["http://localhost:5173"],
    )


@pytest.fixture
def client(test_settings: Settings) -> TestClient:
    """Return FastAPI TestClient for normal HTTP testing."""
    app = create_app(settings=test_settings)
    return TestClient(app)
