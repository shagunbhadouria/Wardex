"""Tests for incident routes (Rule R-44, R-17).

JWT auth added in the Phase 3/4 final audit — the locked contract
requires it unconditionally on all three routes, added here even
though the underlying data is still stub content.
"""

from typing import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import jwt_service
from app.database import get_db
from app.incident_analysis.models import Incident
from app.main import app
from app.services.repository import ServiceRepository

client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def db_client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _make_incident(db_session: Session) -> Incident:
    svc = ServiceRepository(db_session).create(
        name=f"incident-route-test-{uuid4()}", environment="production"
    )
    incident = Incident(service_id=svc.id, severity="high", anomaly_type="cpu_spike")
    db_session.add(incident)
    db_session.flush()
    return incident


def test_list_incidents_rejects_missing_auth() -> None:
    response = client.get("/api/v1/incidents")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_list_incidents_returns_list_envelope() -> None:
    """Checks the envelope, not emptiness.

    The old version asserted the whole incidents table was empty, so it
    passed only on a fresh database and failed on any machine where a real
    run had stored an incident (the canonical container command points at
    the dev database, not a test one). That is a test-isolation bug, not a
    route bug: the endpoint did the right thing both times.
    """
    response = client.get("/api/v1/incidents", headers=_auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert isinstance(body["data"]["incidents"], list)
    assert body["data"]["total"] == len(body["data"]["incidents"])


def test_list_incidents_accepts_optional_filters() -> None:
    response = client.get(
        "/api/v1/incidents",
        params={"status_filter": "open", "severity": "high", "limit": 5},
        headers=_auth_headers(),
    )
    assert response.status_code == 200


def test_get_incident_rejects_missing_auth() -> None:
    response = client.get(f"/api/v1/incidents/{uuid4()}")
    assert response.status_code == 401


def test_get_incident_returns_detail_for_real_incident(
    db_client: TestClient, db_session: Session
) -> None:
    incident = _make_incident(db_session)
    response = db_client.get(
        f"/api/v1/incidents/{incident.id}", headers=_auth_headers()
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["incident"]["id"] == str(incident.id)


def test_get_incident_returns_404_for_unknown_id(db_client: TestClient) -> None:
    response = db_client.get(f"/api/v1/incidents/{uuid4()}", headers=_auth_headers())
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_get_incident_rejects_invalid_uuid() -> None:
    response = client.get("/api/v1/incidents/not-a-uuid", headers=_auth_headers())
    assert response.status_code == 422


def test_resolve_incident_rejects_missing_auth() -> None:
    response = client.post(f"/api/v1/incidents/{uuid4()}/resolve", json={})
    assert response.status_code == 401


def test_resolve_incident_returns_response_for_real_incident(
    db_client: TestClient, db_session: Session
) -> None:
    incident = _make_incident(db_session)
    response = db_client.post(
        f"/api/v1/incidents/{incident.id}/resolve",
        json={"notes": "fixed via restart"},
        headers=_auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["incident"]["id"] == str(incident.id)
    assert body["data"]["postmortem"]

    # The saved postmortem must come back in the incident detail, not only in
    # the resolve response, so the panel can show it after reopening.
    detail = db_client.get(
        f"/api/v1/incidents/{incident.id}", headers=_auth_headers()
    )
    assert detail.status_code == 200
    saved = detail.json()["data"]["incident"]
    assert saved["postmortem"] == body["data"]["postmortem"]


def test_resolve_incident_returns_404_for_unknown_id(db_client: TestClient) -> None:
    response = db_client.post(
        f"/api/v1/incidents/{uuid4()}/resolve",
        json={"notes": "fixed via restart"},
        headers=_auth_headers(),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_resolve_incident_accepts_no_notes(
    db_client: TestClient, db_session: Session
) -> None:
    incident = _make_incident(db_session)
    response = db_client.post(
        f"/api/v1/incidents/{incident.id}/resolve",
        json={},
        headers=_auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True


def test_resolve_incident_rejects_invalid_uuid() -> None:
    response = client.post(
        "/api/v1/incidents/not-a-uuid/resolve", json={}, headers=_auth_headers()
    )
    assert response.status_code == 422


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}])
def test_list_incidents_rejects_out_of_range_limit(params: dict) -> None:
    response = client.get(
        "/api/v1/incidents", params=params, headers=_auth_headers()
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"status": "bogus"},
        {"status_filter": "bogus"},
        {"severity": "bogus"},
    ],
)
def test_list_incidents_rejects_unknown_status_or_severity(
    params: dict,
) -> None:
    response = client.get(
        "/api/v1/incidents", params=params, headers=_auth_headers()
    )
    assert response.status_code == 422
