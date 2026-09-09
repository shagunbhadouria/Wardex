"""Tests for jwt_service (Rule R-44, R-45).

No DB required — pure JWT encode/decode logic. Requires JWT_PRIVATE_KEY
and JWT_PUBLIC_KEY set in the environment (a real RS256 keypair, not a
production secret — see .github/workflows/ci.yml's env block).
"""

from datetime import timedelta
from uuid import uuid4

import pytest
from jose import jwt

from app.auth import jwt_service
from app.config import settings
from app.shared.errors import UnauthorizedError


def test_access_token_round_trips() -> None:
    user_id = uuid4()
    token = jwt_service.create_access_token(user_id=user_id, role="engineer")

    payload = jwt_service.decode_token(token, expected_type="access")

    assert payload["sub"] == str(user_id)
    assert payload["role"] == "engineer"
    assert payload["type"] == "access"
    assert "jti" in payload


def test_refresh_token_round_trips_and_returns_jti() -> None:
    user_id = uuid4()
    token, jti, expires_at = jwt_service.create_refresh_token(
        user_id=user_id, role="admin"
    )

    payload = jwt_service.decode_token(token, expected_type="refresh")

    assert payload["sub"] == str(user_id)
    assert payload["jti"] == jti
    assert expires_at is not None


def test_decode_token_rejects_wrong_type() -> None:
    """A refresh token presented where an access token is expected must
    be rejected — same check verified live via HTTP in this session."""
    user_id = uuid4()
    refresh_token, _jti, _exp = jwt_service.create_refresh_token(
        user_id=user_id, role="engineer"
    )

    with pytest.raises(UnauthorizedError) as exc_info:
        jwt_service.decode_token(refresh_token, expected_type="access")
    assert exc_info.value.code == "TOKEN_INVALID"


def test_decode_token_rejects_expired_token() -> None:
    """Manually crafts an already-expired token, since waiting out a
    real 15-minute expiry in a test would be impractical — the encoding
    path is the same jwt_service.create_access_token uses internally
    (jose.jwt.encode with the same settings.JWT_PRIVATE_KEY), only the
    expiry claim is deliberately in the past."""
    import time

    claims = {
        "sub": str(uuid4()),
        "role": "engineer",
        "type": "access",
        "jti": "expired-test-jti",
        "iat": int(time.time()) - 1000,
        "exp": int(time.time()) - 10,
    }
    token = jwt.encode(claims, settings.JWT_PRIVATE_KEY, algorithm="RS256")

    with pytest.raises(UnauthorizedError) as exc_info:
        jwt_service.decode_token(token, expected_type="access")
    assert exc_info.value.code == "TOKEN_EXPIRED"


def test_decode_token_rejects_tampered_signature() -> None:
    user_id = uuid4()
    token = jwt_service.create_access_token(user_id=user_id, role="engineer")
    tampered = token[:-5] + ("A" * 5)

    with pytest.raises(UnauthorizedError) as exc_info:
        jwt_service.decode_token(tampered, expected_type="access")
    assert exc_info.value.code == "TOKEN_INVALID"


def test_access_and_refresh_tokens_have_distinct_expiry_windows() -> None:
    """Confirms the 15min/7day split from Blueprint v2 Section 2.5 is
    actually encoded, not just documented."""
    user_id = uuid4()
    access = jwt_service.create_access_token(user_id=user_id, role="engineer")
    refresh, _jti, _exp = jwt_service.create_refresh_token(
        user_id=user_id, role="engineer"
    )

    access_payload = jwt_service.decode_token(access, expected_type="access")
    refresh_payload = jwt_service.decode_token(refresh, expected_type="refresh")

    access_lifetime = access_payload["exp"] - access_payload["iat"]
    refresh_lifetime = refresh_payload["exp"] - refresh_payload["iat"]

    assert access_lifetime == int(timedelta(minutes=15).total_seconds())
    assert refresh_lifetime == int(timedelta(days=7).total_seconds())
