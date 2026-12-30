"""Tests for environment-based configuration loading and validation."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_default_settings_disable_debug_and_restrict_cors() -> None:
    """Verify safe defaults: debug is False and CORS does not use wildcard '*'."""
    settings = Settings(_env_file=None)
    assert settings.app_name == "SupportIQ"
    assert settings.app_env == "local"
    assert settings.app_version == "0.1.0"
    assert settings.app_debug is False
    assert "*" not in settings.cors_origins
    assert "http://localhost:5173" in settings.cors_origins


def test_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify environment variables override default configuration values."""
    monkeypatch.setenv("APP_NAME", "SupportIQ-Test")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_VERSION", "0.2.0")
    monkeypatch.setenv("LOG_LEVEL", "warning")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")

    settings = Settings(_env_file=None)
    assert settings.app_name == "SupportIQ-Test"
    assert settings.app_env == "test"
    assert settings.app_version == "0.2.0"
    assert settings.log_level == "WARNING"
    assert settings.cors_origins == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_wildcard_cors_is_rejected() -> None:
    """Verify unrestricted wildcard '*' CORS configuration is rejected."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_origins=["*"])


def test_production_with_debug_enabled_is_rejected() -> None:
    """Verify startup fails when APP_ENV=production and APP_DEBUG=true."""
    with pytest.raises(ValidationError, match="APP_DEBUG must be false"):
        Settings(_env_file=None, app_env="production", app_debug=True)


def test_valid_production_settings_succeed() -> None:
    """Verify APP_ENV=production with APP_DEBUG=false and strong JWT secret is accepted."""
    settings = Settings(
        _env_file=None,
        app_env="production",
        app_debug=False,
        jwt_secret_key="synthetic-prod-jwt-secret-key-at-least-32-chars",
    )
    assert settings.app_env == "production"
    assert settings.app_debug is False
