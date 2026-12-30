"""Tests for health endpoints, headers, 404 handling, and safe error responses."""

import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_root_health_endpoint(client: TestClient) -> None:
    """Verify GET /health returns 200, JSON content-type, and exact liveness payload."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {
        "status": "healthy",
        "service": "SupportIQ",
        "version": "0.1.0",
    }


def test_v1_health_endpoint(client: TestClient) -> None:
    """Verify GET /api/v1/health returns 200 and matches expected liveness payload."""
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {
        "status": "healthy",
        "service": "SupportIQ",
        "version": "0.1.0",
    }


def test_request_id_header_is_generated_and_preserved(client: TestClient) -> None:
    """Verify X-Request-ID is generated as a UUID when omitted and echoed when provided."""
    generated_resp = client.get("/health")
    generated_id = generated_resp.headers.get("X-Request-ID")
    assert generated_id is not None
    uuid.UUID(generated_id)

    custom_id = "req-custom-12345"
    echoed_resp = client.get("/health", headers={"X-Request-ID": custom_id})
    assert echoed_resp.headers.get("X-Request-ID") == custom_id


def test_unknown_endpoint_returns_404_with_safe_envelope(client: TestClient) -> None:
    """Verify unknown endpoints return 404 with structured error envelope and request ID."""
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert response.headers.get("X-Request-ID") is not None
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"] == "The requested resource was not found."
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]


def test_unhandled_exception_returns_safe_500_without_sensitive_details(
    test_settings: Settings,
) -> None:
    """Verify internal exceptions return 500 without stack traces or secret details."""
    app = create_app(settings=test_settings)

    @app.get("/_test-boom")
    async def boom() -> None:
        raise RuntimeError("secret_db_password=super_secret_value_123")

    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/_test-boom")

    assert response.status_code == 500
    assert response.headers.get("X-Request-ID") is not None
    raw_text = response.text
    assert "super_secret_value_123" not in raw_text
    assert "RuntimeError" not in raw_text
    assert "Traceback" not in raw_text

    body = response.json()
    assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert body["error"]["message"] == "An unexpected internal error occurred."
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.parametrize(
    "invalid_id",
    [
        "",
        "   ",
        "bad id with spaces",
        "<script>alert(1)</script>",
        "req/with/slash",
        "a" * 65,
    ],
)
def test_invalid_request_id_is_replaced_with_uuid(client: TestClient, invalid_id: str) -> None:
    """Verify unsafe or oversized X-Request-ID values are replaced with a fresh UUID."""
    response = client.get("/health", headers={"X-Request-ID": invalid_id})
    returned_id = response.headers.get("X-Request-ID")

    assert returned_id is not None
    assert returned_id != invalid_id
    uuid.UUID(returned_id)


def test_http_exception_preserves_standard_headers(test_settings: Settings) -> None:
    """Verify HTTPException preserves WWW-Authenticate, Retry-After, and Allow headers."""
    app = create_app(settings=test_settings)

    @app.get("/_test-401")
    async def unauthorized_route() -> None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.get("/_test-429")
    async def rate_limited_route() -> None:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded.",
            headers={"Retry-After": "30"},
        )

    client = TestClient(app)

    resp_401 = client.get("/_test-401")
    assert resp_401.status_code == 401
    assert resp_401.headers.get("WWW-Authenticate") == "Bearer"
    assert resp_401.headers.get("X-Request-ID") is not None
    assert resp_401.json()["error"]["message"] == "Authentication required."

    resp_429 = client.get("/_test-429")
    assert resp_429.status_code == 429
    assert resp_429.headers.get("Retry-After") == "30"
    assert resp_429.headers.get("X-Request-ID") is not None

    resp_405 = client.post("/health")
    assert resp_405.status_code == 405
    assert "GET" in resp_405.headers.get("Allow", "")
    assert resp_405.headers.get("X-Request-ID") is not None


def test_docs_disabled_in_production() -> None:
    """Verify Swagger, ReDoc, and OpenAPI schema are disabled when app_env='production'."""
    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        app_debug=False,
        jwt_secret_key="synthetic-prod-jwt-secret-key-at-least-32-chars",
    )
    app = create_app(settings=prod_settings)
    client = TestClient(app)

    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/health").status_code == 200
