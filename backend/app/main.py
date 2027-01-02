"""FastAPI application factory and entrypoint."""

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from app.api.health import router as root_health_router
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.metrics import metrics_registry
from app.core.middleware import RequestLoggingMiddleware
from app.core.permissions import RoleName
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import decode_access_token
from app.db.session import create_db_engine, create_session_factory
from app.llm.service import build_llm_providers


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the SupportIQ FastAPI application."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    docs_url = "/docs" if app_settings.app_env in {"local", "dev", "test"} else None
    redoc_url = "/redoc" if app_settings.app_env in {"local", "dev", "test"} else None
    openapi_url = "/openapi.json" if app_settings.app_env in {"local", "dev", "test"} else None

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        if app_settings.database_url:
            engine = create_db_engine(app_settings)
            fastapi_app.state.db_engine = engine
            fastapi_app.state.db_session_factory = create_session_factory(engine)
        else:
            fastapi_app.state.db_engine = None
            fastapi_app.state.db_session_factory = None
        if app_settings.llm_enabled:
            primary_llm, fallback_llm = build_llm_providers(app_settings)
            fastapi_app.state.llm_primary = primary_llm
            fastapi_app.state.llm_fallback = fallback_llm
        else:
            fastapi_app.state.llm_primary = None
            fastapi_app.state.llm_fallback = None
        try:
            yield
        finally:
            for attr in ("llm_primary", "llm_fallback"):
                prov = getattr(fastapi_app.state, attr, None)
                aclose = getattr(prov, "aclose", None) if prov is not None else None
                if aclose is not None:
                    await aclose()
            engine = getattr(fastapi_app.state, "db_engine", None)
            if engine is not None:
                await engine.dispose()

    app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        debug=app_settings.app_debug,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: app_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.state.auth_rate_limiter = SlidingWindowRateLimiter(
        max_requests=app_settings.auth_rate_limit_requests,
        window_seconds=app_settings.auth_rate_limit_window_seconds,
    )
    app.state.business_limiter = SlidingWindowRateLimiter(
        max_requests=60,
        window_seconds=60,
    )
    app.state.chat_rate_limiter = SlidingWindowRateLimiter(
        max_requests=app_settings.chat_rate_limit_requests,
        window_seconds=app_settings.chat_rate_limit_window_seconds,
    )

    register_exception_handlers(app)

    app.include_router(root_health_router)
    app.include_router(api_v1_router)

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics(request: Request) -> PlainTextResponse:
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication credentials were required for metrics.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        token = auth_header.removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication credentials were required for metrics.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        scrape_secret = (
            app_settings.metrics_scrape_token.get_secret_value()
            if app_settings.metrics_scrape_token is not None
            else None
        )
        if scrape_secret and hmac.compare_digest(token, scrape_secret):
            return PlainTextResponse(
                metrics_registry.render_prometheus(),
                media_type="text/plain; version=0.0.4; charset=utf-8",
            )
        try:
            payload = decode_access_token(token, app_settings)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid metrics authentication credentials.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
        if payload.get("role") != RoleName.ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions to view metrics.",
            )
        return PlainTextResponse(
            metrics_registry.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    return app


app = create_app()
