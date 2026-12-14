"""Tests for the chaos injection route (Rule R-44, R-17).

SEC-002 resolved this phase: JWT + Admin role gating now sits in front
of this route (Blueprint v2 Section 2.4: "JWT + Admin"). These tests
verify the auth boundary — unauthenticated, non-admin, and admin
callers — which is the actual security-relevant behavior; scenario
injection logic (Phase 11) runs in app.chaos.service.
"""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth import jwt_service
from app.main import app

client = TestClient(app)


def _admin_headers() -> dict[str, str]:
    token = jwt_service.create_access_token(user_id=uuid4(), role="admin")
    return {"Authorization": f"Bearer {token}"}


def _engineer_headers() -> dict[str, str]:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    return {"Authorization": f"Bearer {token}"}


def test_inject_chaos_rejects_missing_auth() -> None:
    response = client.post(
        "/api/v1/chaos/inject",
        json={
            "scenario": "high-error-rate",
            "service_id": str(uuid4()),
            "duration_seconds": 120,
        },
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_inject_chaos_rejects_non_admin_role() -> None:
    response = client.post(
        "/api/v1/chaos/inject",
        json={"scenario": "high-error-rate", "service_id": str(uuid4())},
        headers=_engineer_headers(),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_inject_chaos_returns_response_for_admin() -> None:
    response = client.post(
        "/api/v1/chaos/inject",
        json={
            "scenario": "high-error-rate",
            "service_id": str(uuid4()),
            "duration_seconds": 120,
        },
        headers=_admin_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert "scenario_id" in body["data"]
    assert "started_at" in body["data"]


def test_inject_chaos_defaults_duration() -> None:
    response = client.post(
        "/api/v1/chaos/inject",
        json={"scenario": "memory-leak", "service_id": str(uuid4())},
        headers=_admin_headers(),
    )
    assert response.status_code == 200


def test_inject_chaos_rejects_missing_scenario() -> None:
    response = client.post(
        "/api/v1/chaos/inject",
        json={"service_id": str(uuid4())},
        headers=_admin_headers(),
    )
    assert response.status_code == 422


def test_inject_chaos_rejects_invalid_service_id() -> None:
    response = client.post(
        "/api/v1/chaos/inject",
        json={"scenario": "x", "service_id": "not-a-uuid"},
        headers=_admin_headers(),
    )
    assert response.status_code == 422


def test_inject_chaos_rejects_unknown_scenario() -> None:
    response = client.post(
        "/api/v1/chaos/inject",
        json={"scenario": "nonsense", "service_id": str(uuid4())},
        headers=_admin_headers(),
    )
    assert response.status_code == 422
