"""Tests for service routes (Rule R-44, R-17, R-45).

Uses dependency_overrides to route every request through the isolated
db_session fixture (rolled back after each test) instead of the app's
real, globally-configured database connection — critical now that
these routes actually touch the DB, not just for a stub response.

Metric endpoint tests moved to app.ingestion.test_routes in the Phase 3
cycle fix, since the metric route handlers themselves now live in
app.ingestion.routes.

Auth headers added in the Phase 3/4 final audit: both routes had no
auth at all until that audit found it live (zero-credential requests
succeeded). Both now require a JWT per the locked contract.
"""

from typing import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import jwt_service
from app.database import get_db
from app.main import app


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _auth_headers() -> dict[str, str]:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    return {"Authorization": f"Bearer {token}"}


def test_list_services_rejects_missing_auth(client: TestClient) -> None:
    """The gap this audit closed: GET must require a JWT now."""
    response = client.get("/api/v1/services")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_create_service_rejects_missing_auth(client: TestClient) -> None:
    """The gap this audit closed: POST must require a JWT now —
    previously created real rows with zero credentials, confirmed live."""
    response = client.post("/api/v1/services", json={"name": "should-fail"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_list_services_returns_real_data(client: TestClient) -> None:
    client.post(
        "/api/v1/services",
        json={"name": "list-test-service"},
        headers=_auth_headers(),
    )
    response = client.get("/api/v1/services", headers=_auth_headers())

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert any(s["name"] == "list-test-service" for s in body["data"]["services"])


def test_create_service_persists_and_returns_real_fields(client: TestClient) -> None:
    response = client.post(
        "/api/v1/services",
        json={"name": "payment-service-real", "environment": "staging"},
        headers=_auth_headers(),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["success"] is True
    assert body["data"]["name"] == "payment-service-real"
    assert body["data"]["environment"] == "staging"
    assert body["data"]["baseline_cpu"] == 0.0
    assert "id" in body["data"]
    assert "created_at" in body["data"]
    assert "updated_at" in body["data"]


def test_create_service_defaults_environment_to_production(client: TestClient) -> None:
    response = client.post(
        "/api/v1/services",
        json={"name": "auth-service-real"},
        headers=_auth_headers(),
    )
    assert response.status_code == 201
    assert response.json()["data"]["environment"] == "production"


def test_create_service_rejects_missing_name(client: TestClient) -> None:
    response = client.post(
        "/api/v1/services",
        json={"environment": "production"},
        headers=_auth_headers(),
    )
    assert response.status_code == 422


def test_create_service_rejects_duplicate_name(client: TestClient) -> None:
    """Real edge case (R-78) the Phase 2 stub could never exercise."""
    client.post(
        "/api/v1/services", json={"name": "dup-test-service"}, headers=_auth_headers()
    )
    response = client.post(
        "/api/v1/services", json={"name": "dup-test-service"}, headers=_auth_headers()
    )

    assert response.status_code == 400
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"
