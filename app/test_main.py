"""Health check and API response envelope tests."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_check_endpoint() -> None:
    """Verifies GET /health returns 200 with standard response envelope.

    Phase 5: status/services now reflect real DB/Redis/Celery
    connectivity (app.shared.health) instead of a hardcoded "starting"
    value — see TECH DEBT OBS-001 resolution in app.main. In this test
    environment there's a real Postgres/Redis (conftest.py assumes
    this — same requirement as every other DB-touching test) but no
    running Celery worker, so celery reads "unhealthy" and overall
    status is "degraded" — that is the correct, honest answer for this
    environment, not a bug to work around.
    """
    response = client.get("/health")
    assert response.status_code == 200

    data = response.json()
    assert data["success"] is True
    assert data["data"]["status"] in {"healthy", "degraded"}
    assert data["data"]["services"]["api"] == "healthy"
    assert data["data"]["services"]["db"] in {"healthy", "unhealthy"}
    assert data["data"]["services"]["redis"] in {"healthy", "unhealthy"}
    assert data["data"]["services"]["celery"] in {"healthy", "unhealthy"}
    assert "version" in data["meta"]
    assert "request_id" in data["meta"]
    assert data["error"] is None


def test_health_check_request_id_header() -> None:
    """Verifies X-Request-ID and X-Process-Time headers are injected by middleware."""
    response = client.get("/health")
    assert "x-request-id" in response.headers
    assert "x-process-time" in response.headers
