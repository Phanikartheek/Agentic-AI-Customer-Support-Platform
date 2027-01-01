"""Tests for Module 9 Prometheus metrics and Admin analytics RBAC."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app


def test_prometheus_metrics_endpoint_exposes_http_counters() -> None:
    app = create_app(settings=Settings(_env_file=None, app_env="test"))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        metrics_resp = client.get("/metrics")
        assert metrics_resp.status_code == 200
        assert "supportiq_http_requests_total" in metrics_resp.text
        assert "supportiq_http_request_duration_seconds_sum" in metrics_resp.text


def test_admin_endpoints_require_authentication() -> None:
    async def _dummy_db():
        yield None

    app = create_app(settings=Settings(_env_file=None, app_env="test"))
    app.dependency_overrides[get_db] = _dummy_db
    with TestClient(app) as client:
        assert client.get("/api/v1/admin/analytics").status_code == 401
        assert client.get("/api/v1/admin/users").status_code == 401
        assert client.get("/api/v1/admin/ai-logs").status_code == 401
