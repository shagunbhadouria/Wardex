"""Tests for auth routes (Rule R-44, R-17, R-45).

/auth/google mocks app.auth.service.exchange_code_for_userinfo — the
name as bound inside AuthService's own module, not
app.auth.google_oauth's module (patching the definition site doesn't
affect an already-imported `from x import y` reference; a real fix
verified live in this session, not assumed — the first version of
these tests patched the wrong location and all three Google-dependent
tests failed for that reason before this was corrected). This is the
one external network boundary in this module (Google's OAuth endpoints
are unreachable from this sandbox's egress allowlist, confirmed live —
see google_oauth.py's TECH DEBT: AUTH-001 docstring). Everything
downstream of that call (user create/update, JWT issuance, Redis) is
real, not mocked.

/auth/refresh needs no external network at all, so it runs fully live
against real Postgres + Redis, same as the rest of this test suite.
"""

from typing import Generator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth.google_oauth import GoogleUserInfo
from app.database import get_db
from app.main import app


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_google_auth_creates_user_and_issues_real_tokens(client: TestClient) -> None:
    """Mocks only the Google network boundary — user creation, JWT
    issuance, and the response envelope are all real."""
    fake_userinfo: GoogleUserInfo = {
        "sub": "google-sub-route-test",
        "email": "routetest@example.com",
        "name": "Route Test User",
    }
    with patch(
        "app.auth.service.exchange_code_for_userinfo",
        new=AsyncMock(return_value=fake_userinfo),
    ):
        response = client.post("/api/v1/auth/google", json={"code": "fake-code"})

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["token"]
    assert body["data"]["refresh_token"]
    assert body["data"]["user"]["email"] == "routetest@example.com"
    assert body["data"]["user"]["role"] in ("admin", "engineer")

    from app.auth import jwt_service

    payload = jwt_service.decode_token(body["data"]["token"], expected_type="access")
    assert payload["sub"] == body["data"]["user"]["id"]


def test_google_auth_rejects_invalid_code(client: TestClient) -> None:
    """Google rejecting the code (invalid/expired/reused) must surface
    as the locked contract's documented error code (INVALID_OAUTH_CODE,
    401).

    Mocks exchange_code_for_userinfo raising UnauthorizedError directly
    — what the real function actually raises on failure (google_oauth.py
    converts every underlying error, network or Google-side, into this
    one type at the source). Raising a raw Exception here instead would
    bypass that real conversion layer and prove nothing about it — that
    was this test's first version, corrected after actually running it
    and inspecting the traceback rather than assuming the permissive
    `in (401, 500)` assertion was fine.
    """
    from app.shared.errors import UnauthorizedError

    with patch(
        "app.auth.service.exchange_code_for_userinfo",
        new=AsyncMock(
            side_effect=UnauthorizedError(
                message="Google OAuth code exchange failed.",
                code="INVALID_OAUTH_CODE",
            )
        ),
    ):
        response = client.post("/api/v1/auth/google", json={"code": "bad-code"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_OAUTH_CODE"


def test_google_auth_rejects_missing_code(client: TestClient) -> None:
    """Boundary validation (R-31): missing required field is a 422, not a 500."""
    response = client.post("/api/v1/auth/google", json={})
    assert response.status_code == 422


def test_refresh_token_rejects_garbage_token(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": "not-a-real-jwt"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_INVALID"


def test_refresh_token_rejects_missing_field(client: TestClient) -> None:
    response = client.post("/api/v1/auth/refresh", json={})
    assert response.status_code == 422


def test_refresh_token_rejects_access_token_used_as_refresh(
    client: TestClient,
) -> None:
    """An access token presented to /auth/refresh must be rejected —
    same type-confusion check verified at the jwt_service unit level,
    exercised here through the real HTTP route."""
    from uuid import uuid4

    from app.auth import jwt_service

    access_token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": access_token}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_INVALID"


def test_full_refresh_rotation_via_http(client: TestClient) -> None:
    """End-to-end: create a real user via /auth/google (Google mocked,
    everything downstream real), rotate the resulting refresh token via
    the real HTTP endpoint, confirm the old token is rejected on reuse.

    Creates the user through the HTTP client itself, matching this
    codebase's established test pattern (see services/test_routes.py) —
    not a second direct DB connection, which would sit outside the
    db_session fixture's transaction and risk leaking rows on failure.
    """
    fake_userinfo: GoogleUserInfo = {
        "sub": "google-sub-rotation-test",
        "email": "rotation@example.com",
        "name": None,
    }
    with patch(
        "app.auth.service.exchange_code_for_userinfo",
        new=AsyncMock(return_value=fake_userinfo),
    ):
        login_response = client.post(
            "/api/v1/auth/google", json={"code": "fake-code"}
        )
    refresh_token = login_response.json()["data"]["refresh_token"]

    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["token"]
    assert body["data"]["refresh_token"]
    assert body["data"]["refresh_token"] != refresh_token

    reuse_response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert reuse_response.status_code == 401


def test_refresh_with_revoke_flag_blacklists_and_returns_empty(
    client: TestClient,
) -> None:
    fake_userinfo: GoogleUserInfo = {
        "sub": "google-sub-revoke-test",
        "email": "revoke@example.com",
        "name": None,
    }
    with patch(
        "app.auth.service.exchange_code_for_userinfo",
        new=AsyncMock(return_value=fake_userinfo),
    ):
        login_response = client.post(
            "/api/v1/auth/google", json={"code": "fake-code"}
        )
    refresh_token = login_response.json()["data"]["refresh_token"]

    response = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token, "revoke": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["token"] == ""
    assert body["data"]["refresh_token"] == ""
