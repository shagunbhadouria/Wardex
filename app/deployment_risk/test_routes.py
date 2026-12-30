"""Tests for deployment routes (Rule R-44, R-17, R-45).

Phase 6: POST /webhook now requires a valid GitHub HMAC-SHA256
signature (X-Hub-Signature-256) and a real push-event payload shape,
and persists a Deployment row + dispatches async XGBoost scoring.
GET /deployments reads real rows from PostgreSQL. The Phase 2 stub
tests this file used to have (unsigned, schema-free webhook payloads
accepted; a hardcoded empty list from GET) are gone — they tested
behavior that no longer exists, not behavior this phase's code
regresses.
"""

import hashlib
import hmac
import json
from typing import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import jwt_service
from app.celery_app import celery
from app.config import settings
from app.database import get_db
from app.main import app
from app.services.repository import ServiceRepository

# Phase 6: the webhook route dispatches score_deployment.delay(), same
# reasoning as Phase 5's ingestion route tests — eager mode so these
# tests exercise the HTTP contract without needing a real broker.
celery.conf.update(task_always_eager=True, task_eager_propagates=False)

WEBHOOK_SECRET = "test_webhook_secret_12345"  # pragma: allowlist secret


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Overrides get_db to use the transactional test session, same
    fixture pattern as app.ingestion.test_routes — without this, a
    service created via db_session in a test is invisible to the route
    handler's own separately-opened session. The plain module-level
    TestClient(app) this file used before Phase 6 never needed this
    override because Phase 2's stub route never touched the database at
    all."""

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _auth_headers() -> dict[str, str]:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    return {"Authorization": f"Bearer {token}"}


def _signed_headers(body: bytes, secret: str = WEBHOOK_SECRET) -> dict[str, str]:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return {"X-Hub-Signature-256": f"sha256={digest}"}


def _push_payload_bytes() -> bytes:
    payload = {
        "ref": "refs/heads/main",
        "head_commit": {
            "id": "abc123def456" + "0" * 27,  # pragma: allowlist secret
            "author": {"name": "Jane Dev", "email": "jane@example.com"},
            "added": ["app/foo.py"],
            "removed": [],
            "modified": ["app/bar.py"],
        },
        "sender": {"login": "janedev"},
    }
    return json.dumps(payload).encode("utf-8")


def _make_service(db_session: Session) -> str:
    svc = ServiceRepository(db_session).create(
        name="webhook-route-test-service", environment="production"
    )
    return str(svc.id)


def test_webhook_rejects_missing_signature(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", WEBHOOK_SECRET)
    service_id = _make_service(db_session)

    response = client.post(
        f"/api/v1/deployments/webhook?service_id={service_id}",
        content=_push_payload_bytes(),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_SIGNATURE"


def test_webhook_rejects_wrong_signature(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", WEBHOOK_SECRET)
    service_id = _make_service(db_session)
    body = _push_payload_bytes()

    response = client.post(
        f"/api/v1/deployments/webhook?service_id={service_id}",
        content=body,
        headers={
            **_signed_headers(body, secret="wrong_secret"),  # pragma: allowlist secret
            "Content-Type": "application/json",
        },
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_SIGNATURE"


def test_webhook_rejects_missing_service_id(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", WEBHOOK_SECRET)
    body = _push_payload_bytes()

    response = client.post(
        "/api/v1/deployments/webhook",
        content=body,
        headers={**_signed_headers(body), "Content-Type": "application/json"},
    )

    assert response.status_code == 422


def test_webhook_rejects_unknown_service_id(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", WEBHOOK_SECRET)
    body = _push_payload_bytes()
    fake_service_id = uuid4()

    response = client.post(
        f"/api/v1/deployments/webhook?service_id={fake_service_id}",
        content=body,
        headers={**_signed_headers(body), "Content-Type": "application/json"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_webhook_accepts_valid_signed_push_and_dispatches_scoring(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real end-to-end route behavior: valid signature + valid payload +
    known service_id -> 202, a real Deployment row persisted, and async
    scoring dispatched (not scored synchronously in this response —
    risk_score in the immediate response is None, not a fake 0.0)."""
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", WEBHOOK_SECRET)
    service_id = _make_service(db_session)
    body = _push_payload_bytes()

    response = client.post(
        f"/api/v1/deployments/webhook?service_id={service_id}",
        content=body,
        headers={**_signed_headers(body), "Content-Type": "application/json"},
    )

    assert response.status_code == 202
    data = response.json()["data"]
    assert "deployment_id" in data
    assert data["risk_score"] is None


def test_webhook_rejects_null_head_commit(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", WEBHOOK_SECRET)
    service_id = _make_service(db_session)
    body = json.dumps({"ref": "refs/heads/main", "head_commit": None}).encode("utf-8")

    response = client.post(
        f"/api/v1/deployments/webhook?service_id={service_id}",
        content=body,
        headers={**_signed_headers(body), "Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_list_deployments_rejects_missing_auth(client: TestClient) -> None:
    response = client.get("/api/v1/deployments")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_list_deployments_reads_real_rows(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real behavior (Phase 6): GET returns actual persisted rows, not a
    hardcoded empty list."""
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", WEBHOOK_SECRET)
    service_id = _make_service(db_session)
    body = _push_payload_bytes()
    client.post(
        f"/api/v1/deployments/webhook?service_id={service_id}",
        content=body,
        headers={**_signed_headers(body), "Content-Type": "application/json"},
    )

    response = client.get("/api/v1/deployments", headers=_auth_headers())

    assert response.status_code == 200
    deployments = response.json()["data"]["deployments"]
    assert any(d["service_id"] == service_id for d in deployments)


def test_list_deployments_accepts_optional_filters(client: TestClient) -> None:
    response = client.get(
        "/api/v1/deployments",
        params={
            "service_id": "00000000-0000-0000-0000-000000000000",
            "limit": 10,
        },
        headers=_auth_headers(),
    )
    assert response.status_code == 200


def test_list_deployments_rejects_invalid_service_id(client: TestClient) -> None:
    response = client.get(
        "/api/v1/deployments",
        params={"service_id": "not-a-uuid"},
        headers=_auth_headers(),
    )
    assert response.status_code == 422


@pytest.mark.parametrize("limit", [0, 201])
def test_list_deployments_rejects_out_of_range_limit(
    client: TestClient, limit: int
) -> None:
    response = client.get(
        "/api/v1/deployments",
        params={"limit": limit},
        headers=_auth_headers(),
    )
    assert response.status_code == 422
