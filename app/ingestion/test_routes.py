"""Tests for metric ingestion routes (Rule R-44, R-17, R-45).

Moved from app.services.test_routes in the Phase 3 cycle fix, since the
route handlers themselves now live in app.ingestion.routes.

Uses dependency_overrides to route every request through the isolated
db_session fixture (rolled back after each test) instead of the app's
real, globally-configured database connection.

Auth headers added in the Phase 3/4 final audit: these routes had no
auth attached at all until that audit found it live (POST returned 201
with zero credentials). GET now requires a JWT (engineer role is
sufficient — Blueprint v2 Section 2.5's RBAC table doesn't restrict
reads to admin), POST requires the shared metrics API key.
"""

from typing import Generator
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import jwt_service
from app.celery_app import celery
from app.config import settings
from app.database import get_db
from app.main import app

# Phase 5: MetricSnapshotService.ingest() now calls
# run_anomaly_detection.delay(), which needs a broker connection unless
# Celery runs in eager mode. Route tests care about the HTTP contract
# (status code, response shape) and the DB write, not about exercising
# a real Redis round-trip — that's covered separately in
# app.ingestion.test_tasks. task_eager_propagates=False so a task-side
# exception can't turn an otherwise-correct 201 response into a test
# failure that has nothing to do with what this file is testing.
celery.conf.update(task_always_eager=True, task_eager_propagates=False)


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _jwt_headers(role: str = "engineer") -> dict[str, str]:
    token = jwt_service.create_access_token(user_id=uuid4(), role=role)
    return {"Authorization": f"Bearer {token}"}


def _api_key_headers() -> dict[str, str]:
    return {"X-API-Key": settings.METRICS_API_KEY}


def test_get_service_metrics_rejects_missing_auth(client: TestClient) -> None:
    """The gap this audit closed: GET must require a JWT now."""
    response = client.get(f"/api/v1/services/{uuid4()}/metrics")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_ingest_metrics_rejects_missing_auth(client: TestClient) -> None:
    """The gap this audit closed: POST must require an API key now —
    previously returned 201 with zero credentials, confirmed live."""
    response = client.post(
        f"/api/v1/services/{uuid4()}/metrics",
        json={
            "cpu_percent": 1.0,
            "memory_percent": 1.0,
            "error_rate": 0.0,
            "api_latency_ms": 1.0,
        },
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_ingest_metrics_rejects_wrong_api_key(client: TestClient) -> None:
    response = client.post(
        f"/api/v1/services/{uuid4()}/metrics",
        json={
            "cpu_percent": 1.0,
            "memory_percent": 1.0,
            "error_rate": 0.0,
            "api_latency_ms": 1.0,
        },
        headers={"X-API-Key": "definitely-wrong-key"},
    )
    assert response.status_code == 401


def test_ingest_metrics_rejects_jwt_instead_of_api_key(client: TestClient) -> None:
    """A valid JWT must not satisfy the API-key requirement — the two
    mechanisms are for different principals (human vs machine agent,
    Blueprint v2 Section 2.5's RBAC table) and must not be
    interchangeable."""
    response = client.post(
        f"/api/v1/services/{uuid4()}/metrics",
        json={
            "cpu_percent": 1.0,
            "memory_percent": 1.0,
            "error_rate": 0.0,
            "api_latency_ms": 1.0,
        },
        headers=_jwt_headers(),
    )
    assert response.status_code == 401


def test_get_service_metrics_404s_for_nonexistent_service(client: TestClient) -> None:
    """Real edge case: a random UUID must 404, not silently succeed with
    an empty list — the Phase 2 stub could never distinguish these."""
    response = client.get(f"/api/v1/services/{uuid4()}/metrics", headers=_jwt_headers())
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_get_service_metrics_rejects_invalid_uuid(client: TestClient) -> None:
    response = client.get("/api/v1/services/not-a-uuid/metrics", headers=_jwt_headers())
    assert response.status_code == 422


def test_ingest_and_then_read_back_metrics(client: TestClient) -> None:
    """Full happy-path integration test (R-78: HTTP -> service -> DB ->
    response), the exact criterion this vertical slice exists to prove."""
    create_response = client.post(
        "/api/v1/services",
        json={"name": "metrics-integration-service"},
        headers=_jwt_headers(),
    )
    service_id = create_response.json()["data"]["id"]

    ingest_response = client.post(
        f"/api/v1/services/{service_id}/metrics",
        json={
            "cpu_percent": 42.5,
            "memory_percent": 60.0,
            "error_rate": 0.01,
            "api_latency_ms": 120.0,
            "request_count": 500,
        },
        headers=_api_key_headers(),
    )
    assert ingest_response.status_code == 201
    ingest_body = ingest_response.json()
    assert ingest_body["success"] is True
    assert ingest_body["data"]["snapshot_id"] is not None  # real DB-assigned id now
    assert ingest_body["data"]["service_id"] == service_id

    read_response = client.get(
        f"/api/v1/services/{service_id}/metrics", headers=_jwt_headers()
    )
    assert read_response.status_code == 200
    metrics = read_response.json()["data"]["metrics"]
    assert len(metrics) == 1
    assert metrics[0]["cpu_percent"] == 42.5


def test_ingest_metrics_dispatches_anomaly_detection_task(client: TestClient) -> None:
    """Phase 5's actual new behavior: ingestion enqueues async scoring
    rather than scoring inline or not at all. Mocks .delay() directly
    (rather than relying on eager-mode side effects) so this test fails
    if the dispatch call is ever removed, independent of how the task
    itself behaves."""
    create_response = client.post(
        "/api/v1/services",
        json={"name": "metrics-dispatch-test-service"},
        headers=_jwt_headers(),
    )
    service_id = create_response.json()["data"]["id"]

    with patch("app.ingestion.service.run_anomaly_detection.delay") as mock_delay:
        ingest_response = client.post(
            f"/api/v1/services/{service_id}/metrics",
            json={
                "cpu_percent": 42.5,
                "memory_percent": 60.0,
                "error_rate": 0.01,
                "api_latency_ms": 120.0,
                "request_count": 500,
            },
            headers=_api_key_headers(),
        )

    assert ingest_response.status_code == 201
    snapshot_id = ingest_response.json()["data"]["snapshot_id"]
    mock_delay.assert_called_once_with(snapshot_id)


def test_ingest_metrics_404s_for_nonexistent_service(client: TestClient) -> None:
    response = client.post(
        f"/api/v1/services/{uuid4()}/metrics",
        json={
            "cpu_percent": 1.0,
            "memory_percent": 1.0,
            "error_rate": 0.0,
            "api_latency_ms": 1.0,
        },
        headers=_api_key_headers(),
    )
    assert response.status_code == 404


def test_ingest_service_metrics_rejects_missing_required_field(
    client: TestClient,
) -> None:
    response = client.post(
        f"/api/v1/services/{uuid4()}/metrics",
        json={"cpu_percent": 10.0},
        headers=_api_key_headers(),
    )
    assert response.status_code == 422
