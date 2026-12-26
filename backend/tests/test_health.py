"""Tests for health endpoints, headers, 404 handling, and safe error responses."""

import uuid

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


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
