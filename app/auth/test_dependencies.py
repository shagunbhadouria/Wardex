"""Tests for auth dependencies (Rule R-44, R-45).

Uses a throwaway FastAPI app with routes wired to each dependency in
isolation, rather than testing only indirectly through real routes
(app.chaos.test_routes.py covers require_role at the integration level;
these are the focused unit-level equivalents plus require_api_key,
which no real route uses yet).
"""

from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth import jwt_service
from app.auth.dependencies import (
    CurrentUser,
    get_current_user,
    require_api_key,
    require_role,
)
from app.config import settings
from app.shared.middleware import register_error_handlers


@pytest.fixture()
def dep_app() -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/protected")
    async def protected(user: CurrentUser = Depends(get_current_user)):
        return {"user_id": str(user.user_id), "role": user.role}

    @app.get("/admin-only")
    async def admin_only(user: CurrentUser = Depends(require_role("admin"))):
        return {"ok": True}

    @app.get("/admin-or-engineer")
    async def admin_or_engineer(
        user: CurrentUser = Depends(require_role("admin", "engineer")),
    ):
        return {"role": user.role}

    @app.get("/agent-only")
    async def agent_only(key: str = Depends(require_api_key)):
        return {"ok": True}

    return app


def test_get_current_user_rejects_missing_header(dep_app: FastAPI) -> None:
    client = TestClient(dep_app)
    response = client.get("/protected")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_get_current_user_accepts_valid_token(dep_app: FastAPI) -> None:
    client = TestClient(dep_app)
    user_id = uuid4()
    token = jwt_service.create_access_token(user_id=user_id, role="engineer")

    response = client.get(
        "/protected", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert response.json() == {"user_id": str(user_id), "role": "engineer"}


def test_get_current_user_rejects_refresh_token(dep_app: FastAPI) -> None:
    client = TestClient(dep_app)
    token, _jti, _exp = jwt_service.create_refresh_token(
        user_id=uuid4(), role="engineer"
    )

    response = client.get(
        "/protected", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_INVALID"


def test_require_role_rejects_wrong_role_with_403_not_404(dep_app: FastAPI) -> None:
    """OWASP A01 coverage (Blueprint v2 Section 2.5): unauthorized
    returns 403, not 404."""
    client = TestClient(dep_app)
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")

    response = client.get(
        "/admin-only", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_require_role_accepts_matching_role(dep_app: FastAPI) -> None:
    client = TestClient(dep_app)
    token = jwt_service.create_access_token(user_id=uuid4(), role="admin")

    response = client.get(
        "/admin-only", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200


def test_require_role_accepts_any_of_multiple_allowed_roles(dep_app: FastAPI) -> None:
    client = TestClient(dep_app)
    engineer_token = jwt_service.create_access_token(
        user_id=uuid4(), role="engineer"
    )
    admin_token = jwt_service.create_access_token(user_id=uuid4(), role="admin")
    agent_token = jwt_service.create_access_token(
        user_id=uuid4(), role="service_agent"
    )

    r1 = client.get(
        "/admin-or-engineer", headers={"Authorization": f"Bearer {engineer_token}"}
    )
    r2 = client.get(
        "/admin-or-engineer", headers={"Authorization": f"Bearer {admin_token}"}
    )
    r3 = client.get(
        "/admin-or-engineer", headers={"Authorization": f"Bearer {agent_token}"}
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 403


def test_require_api_key_rejects_missing_header(dep_app: FastAPI) -> None:
    client = TestClient(dep_app)
    response = client.get("/agent-only")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_require_api_key_rejects_wrong_key(dep_app: FastAPI) -> None:
    client = TestClient(dep_app)
    response = client.get("/agent-only", headers={"X-API-Key": "wrong-key"})
    assert response.status_code == 401


def test_require_api_key_accepts_correct_key(dep_app: FastAPI) -> None:
    client = TestClient(dep_app)
    response = client.get(
        "/agent-only", headers={"X-API-Key": settings.METRICS_API_KEY}
    )
    assert response.status_code == 200


def test_require_api_key_fails_closed_when_unconfigured(
    dep_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unconfigured shared secret must never mean "accept any key" —
    verifies require_api_key's own documented fail-closed behavior."""
    monkeypatch.setattr(settings, "METRICS_API_KEY", "")
    client = TestClient(dep_app)

    response = client.get("/agent-only", headers={"X-API-Key": "anything"})
    assert response.status_code == 401
