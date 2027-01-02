"""Environment-based application configuration."""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="SupportIQ", min_length=1, max_length=100)
    app_env: str = Field(default="local", pattern="^(local|dev|staging|production|test)$")
    app_version: str = Field(default="0.1.0", min_length=1, max_length=32)
    app_debug: bool = Field(default=False)
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    database_url: str | None = Field(default=None, repr=False)
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=50)
    db_pool_timeout: int = Field(default=30, ge=1, le=120)
    db_pool_recycle: int = Field(default=1800, ge=60, le=7200)
    db_echo: bool = Field(default=False)
    jwt_secret_key: str | None = Field(default=None, repr=False)
    jwt_algorithm: str = Field(default="HS256", pattern="^(HS256|HS384|HS512)$")
    jwt_access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)
    auth_rate_limit_requests: int = Field(default=10, ge=1, le=1000)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    chat_rate_limit_requests: int = Field(default=20, ge=1, le=1000)
    chat_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    metrics_scrape_token: SecretStr | None = Field(default=None)
    llm_enabled: bool = Field(default=False)
    llm_primary_provider: str = Field(default="gemini", pattern="^(gemini|openrouter)$")
    llm_fallback_provider: str = Field(default="openrouter", pattern="^(gemini|openrouter)$")
    gemini_api_key: SecretStr | None = Field(default=None)
    gemini_model_id: str = Field(default="gemini-3.1-flash-lite", min_length=1, max_length=128)
    gemini_embedding_model_id: str = Field(
        default="gemini-embedding-001", min_length=1, max_length=128
    )
    gemini_timeout_seconds: float = Field(default=4.0, gt=0.0, le=60.0)
    rag_embedding_dimensions: int = Field(default=768, ge=64, le=3072)
    rag_chunk_size_tokens: int = Field(default=300, ge=50, le=1000)
    rag_chunk_overlap_tokens: int = Field(default=50, ge=0, le=300)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_min_relevance_score: float = Field(default=0.15, ge=0.0, le=1.0)
    openrouter_api_key: SecretStr | None = Field(default=None)
    openrouter_model_id: str = Field(default="openrouter/free", min_length=1, max_length=128)
    openrouter_timeout_seconds: float = Field(default=6.0, gt=0.0, le=60.0)
    openrouter_max_tokens: int = Field(default=256, ge=64, le=2048)
    openrouter_disable_reasoning: bool = Field(default=True)
    llm_total_timeout_seconds: float = Field(default=10.0, gt=0.0, le=120.0)

    @field_validator("openrouter_model_id")
    @classmethod
    def validate_openrouter_free_model(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned != "openrouter/free" and not cleaned.endswith(":free"):
            raise ValueError("OPENROUTER_MODEL_ID must be 'openrouter/free' or end with ':free'.")
        return cleaned

    @field_validator("gemini_api_key", "openrouter_api_key", "metrics_scrape_token", mode="before")
    @classmethod
    def normalize_optional_secret(cls, value: str | SecretStr | None) -> str | SecretStr | None:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            raw = value.get_secret_value().strip()
            return value if raw and not raw.startswith("replace_with_") else None
        cleaned = value.strip()
        if not cleaned or cleaned.startswith("replace_with_"):
            return None
        return cleaned

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        if isinstance(value, str):
            return value.upper().strip()
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        else:
            origins = [origin.strip() for origin in value if origin.strip()]

        if "*" in origins:
            raise ValueError("Wildcard '*' CORS origin is not permitted.")
        return origins

    @field_validator("database_url", mode="before")
    @classmethod
    def validate_database_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the 'postgresql+asyncpg://' scheme.")
        return cleaned

    @model_validator(mode="after")
    def validate_production_safety(self) -> "Settings":
        """Prevent startup when debug mode is enabled or JWT secret is weak in production."""
        if self.app_env == "production" and self.app_debug:
            raise ValueError("APP_DEBUG must be false when APP_ENV is 'production'.")
        if self.app_env == "production" and (
            not self.jwt_secret_key
            or len(self.jwt_secret_key) < 32
            or "replace_with" in self.jwt_secret_key
        ):
            raise ValueError("JWT_SECRET_KEY must be a strong secret (>= 32 chars) in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
