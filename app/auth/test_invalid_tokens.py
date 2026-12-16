"""P10-3: invalid-token cases through HTTP, each 401 with a contract code.

Every response must also be free of stack traces and internal paths (R-59).
"""

import base64
import hashlib
import hmac
import json
import time
from typing import Generator
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy.orm import Session

from app.auth import jwt_service
from app.auth.dependencies import CurrentUser, get_current_user
from app.auth.google_oauth import GoogleUserInfo
from app.config import settings
from app.database import get_db
from app.main import app
from app.shared.middleware import register_error_handlers


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _assert_clean_401(response, code: str) -> None:
    assert response.status_code == 401
    assert response.json()["error"]["code"] == code
    text = response.text
    assert "Traceback" not in text
    assert 'File "' not in text
    assert "/app/" not in text


@pytest.fixture()
def dep_app() -> FastAPI:
    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.get("/protected")
    async def protected(user: CurrentUser = Depends(get_current_user)):
        return {"user_id": str(user.user_id), "role": user.role}

    return test_app


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_missing_bearer_header_returns_unauthorized(client: TestClient) -> None:
    response = client.get("/api/v1/services")
    _assert_clean_401(response, "UNAUTHORIZED")


def test_expired_access_token_returns_token_expired(dep_app: FastAPI) -> None:
    claims = {
        "sub": str(uuid4()),
        "role": "engineer",
        "type": "access",
        "jti": "expired",
        "iat": int(time.time()) - 1000,
        "exp": int(time.time()) - 10,
    }
    token = jwt.encode(claims, settings.JWT_PRIVATE_KEY, algorithm="RS256")
    response = TestClient(dep_app).get("/protected", headers=_bearer(token))
    _assert_clean_401(response, "TOKEN_EXPIRED")


def test_bad_signature_returns_token_invalid(dep_app: FastAPI) -> None:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    tampered = token[:-5] + "AAAAA"
    response = TestClient(dep_app).get("/protected", headers=_bearer(tampered))
    _assert_clean_401(response, "TOKEN_INVALID")


def test_tampered_payload_returns_token_invalid(dep_app: FastAPI) -> None:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    header, payload, signature = token.split(".")
    raw = json.loads(base64.urlsafe_b64decode(payload + "=="))
    raw["role"] = "admin"
    forged = ".".join(
        [header, _b64(json.dumps(raw).encode()), signature]
    )
    response = TestClient(dep_app).get("/protected", headers=_bearer(forged))
    _assert_clean_401(response, "TOKEN_INVALID")


def test_alg_none_token_returns_token_invalid(dep_app: FastAPI) -> None:
    header = _b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    payload = _b64(
        json.dumps(
            {
                "sub": str(uuid4()),
                "role": "admin",
                "type": "access",
                "exp": int(time.time()) + 600,
            }
        ).encode()
    )
    token = f"{header}.{payload}."
    response = TestClient(dep_app).get("/protected", headers=_bearer(token))
    _assert_clean_401(response, "TOKEN_INVALID")


def test_token_signed_with_wrong_key_returns_token_invalid(
    dep_app: FastAPI,
) -> None:
    private_key = rsa.generate_private_key(
        public_exponent=65537, key_size=2048
    ).private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    claims = {
        "sub": str(uuid4()),
        "role": "engineer",
        "type": "access",
        "jti": "wrong-key",
        "exp": int(time.time()) + 600,
    }
    token = jwt.encode(claims, private_key, algorithm="RS256")
    response = TestClient(dep_app).get("/protected", headers=_bearer(token))
    _assert_clean_401(response, "TOKEN_INVALID")


def test_hs256_signed_with_public_key_returns_token_invalid(
    dep_app: FastAPI,
) -> None:
    """Algorithm confusion: HS256 keyed with the public key must be rejected."""
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(
        json.dumps(
            {
                "sub": str(uuid4()),
                "role": "admin",
                "type": "access",
                "exp": int(time.time()) + 600,
            }
        ).encode()
    )
    # jose refuses to encode this, so build the HS256 token directly.
    signing_input = f"{header}.{payload}".encode()
    signature = hmac.new(
        settings.JWT_PUBLIC_KEY.encode(), signing_input, hashlib.sha256
    ).digest()
    token = f"{header}.{payload}.{_b64(signature)}"
    response = TestClient(dep_app).get("/protected", headers=_bearer(token))
    _assert_clean_401(response, "TOKEN_INVALID")


def _google_login(client: TestClient, sub: str) -> str:
    fake_userinfo: GoogleUserInfo = {
        "sub": sub,
        "email": f"{sub}@example.com",
        "name": None,
    }
    with patch(
        "app.auth.service.exchange_code_for_userinfo",
        new=AsyncMock(return_value=fake_userinfo),
    ):
        login = client.post(
            "/api/v1/auth/google", json={"code": "fake-code"}
        )
    assert login.status_code == 200
    token: str = login.json()["data"]["refresh_token"]
    return token


def test_refresh_token_reuse_after_rotation_returns_401(
    client: TestClient,
) -> None:
    refresh = _google_login(client, "p10-rotation")
    first = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert first.status_code == 200
    reuse = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh}
    )
    _assert_clean_401(reuse, "TOKEN_EXPIRED")


def test_refresh_token_reuse_after_revoke_returns_401(
    client: TestClient,
) -> None:
    refresh = _google_login(client, "p10-revoke")
    logout = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh, "revoke": True},
    )
    assert logout.status_code == 200
    reuse = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh}
    )
    _assert_clean_401(reuse, "TOKEN_EXPIRED")
