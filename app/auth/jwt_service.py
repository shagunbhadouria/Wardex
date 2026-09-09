"""JWT issuance and verification (Blueprint v2 Section 2.5).

RS256, not HS256 — OWASP A02 Cryptographic Failures coverage explicitly
requires "JWT signed RS256" (2.5's OWASP table), and RS256's asymmetric
keypair means only the holder of JWT_PRIVATE_KEY can mint tokens while
any service holding only JWT_PUBLIC_KEY can verify them — relevant if
this ever splits into more than one backend process reading tokens.

Access tokens: 15 min expiry (JWT_ACCESS_TOKEN_EXPIRE_MINUTES).
Refresh tokens: 7 day expiry (JWT_REFRESH_TOKEN_EXPIRE_DAYS), tracked in
Redis so they can be blacklisted before their natural expiry (rotation,
explicit logout via the revoke flag on /auth/refresh — Blueprint v2
Section 2.4's WHY note: "/auth/logout folded into /auth/refresh
accepting a revoke flag").
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import ExpiredSignatureError, JWTError, jwt

from app.config import settings
from app.shared.constants import (
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES,
    JWT_REFRESH_TOKEN_EXPIRE_DAYS,
)
from app.shared.errors import UnauthorizedError

JWT_ALGORITHM = "RS256"


def _create_token(
    *, subject: str, role: str, token_type: str, expires_delta: timedelta
) -> tuple[str, str, datetime]:
    """Encodes a JWT and returns (token, jti, expires_at).

    jti (JWT ID) is a fresh UUID per token — required so refresh tokens
    can be individually blacklisted in Redis by ID rather than needing
    to store/compare the full token string (Blueprint v2 Section 2.5:
    "refresh token ... stored in Redis with blacklist support").
    """
    now = datetime.now(timezone.utc)
    expires_at = now + expires_delta
    jti = str(uuid.uuid4())
    claims: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": token_type,
        "jti": jti,
        "iat": now,
        "exp": expires_at,
    }
    token = jwt.encode(claims, settings.JWT_PRIVATE_KEY, algorithm=JWT_ALGORITHM)
    return token, jti, expires_at


def create_access_token(*, user_id: uuid.UUID, role: str) -> str:
    """Issues a short-lived access token — not tracked in Redis. A
    stolen access token is only usable for its 15-minute window
    (Blueprint v2 Section 2.5's stated rationale for short access +
    long refresh with blacklist, rather than one long-lived token)."""
    token, _jti, _exp = _create_token(
        subject=str(user_id),
        role=role,
        token_type="access",
        expires_delta=timedelta(minutes=JWT_ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return token


def create_refresh_token(*, user_id: uuid.UUID, role: str) -> tuple[str, str, datetime]:
    """Issues a refresh token, returning (token, jti, expires_at) so the
    caller can register the jti in Redis for blacklist tracking."""
    return _create_token(
        subject=str(user_id),
        role=role,
        token_type="refresh",
        expires_delta=timedelta(days=JWT_REFRESH_TOKEN_EXPIRE_DAYS),
    )


def decode_token(token: str, *, expected_type: str) -> dict[str, Any]:
    """Verifies signature and expiry, and checks the `type` claim matches
    what the caller expects — prevents a refresh token being replayed as
    an access token or vice versa, which a bare jwt.decode() would not
    catch on its own since both are valid, correctly-signed JWTs.

    Raises UnauthorizedError (401, not 500 — OWASP A07 coverage: "expired
    tokens return 401 not 500") for every failure mode: expired, tampered,
    malformed, or wrong type.
    """
    try:
        payload = jwt.decode(
            token, settings.JWT_PUBLIC_KEY, algorithms=[JWT_ALGORITHM]
        )
    except ExpiredSignatureError as exc:
        raise UnauthorizedError(
            message="Token has expired.", code="TOKEN_EXPIRED"
        ) from exc
    except JWTError as exc:
        raise UnauthorizedError(
            message="Invalid or malformed token.", code="TOKEN_INVALID"
        ) from exc

    if payload.get("type") != expected_type:
        raise UnauthorizedError(
            message=f"Expected a {expected_type} token.", code="TOKEN_INVALID"
        )
    # jose.jwt.decode is untyped upstream (returns Any) — cast explicitly
    # rather than let warn_return_any flag a boundary that is genuinely
    # fine: `claims` in _create_token above is already dict[str, Any].
    return dict(payload)
