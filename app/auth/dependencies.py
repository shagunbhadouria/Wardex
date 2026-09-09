"""FastAPI auth dependencies (Blueprint v2 Section 2.4/2.5).

Three independent mechanisms, matching the locked API contract's Auth
column exactly:
  - JWT: get_current_user, require_role() — for user-facing endpoints.
  - API Key: require_api_key — for POST /services/:id/metrics (machine
    agents posting metrics use a per-service key, not a JWT).
  - GitHub HMAC: intentionally NOT here — that's request-body signature
    verification specific to the webhook payload, not a reusable
    Depends() dependency; it belongs with the deployment_risk webhook
    handler when that route is wired to real logic.

RBAC (Blueprint v2 Section 2.5's OWASP A01 coverage): unauthorized
returns 403, not 404 — require_role() raises ForbiddenError (403), never
NotFoundError, so a caller without permission learns they lack access
rather than being told the resource doesn't exist.
"""

import hashlib
from typing import Callable
from uuid import UUID

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth import jwt_service
from app.config import settings
from app.shared.errors import ForbiddenError, UnauthorizedError

_bearer_scheme = HTTPBearer(auto_error=False)


class CurrentUser:
    """The authenticated principal for a request — enough to authorize,
    not a full User row (no DB round trip needed just to check a role;
    the JWT's own claims already carry user_id and role)."""

    def __init__(self, user_id: UUID, role: str) -> None:
        self.user_id = user_id
        self.role = role


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> CurrentUser:
    """Verifies the Authorization: Bearer <access_token> header.

    Raises UnauthorizedError (401) if the header is missing or the token
    is invalid/expired/wrong-type — matches every JWT-protected endpoint
    in the locked contract table returning UNAUTHORIZED on auth failure.
    """
    if credentials is None:
        raise UnauthorizedError(message="Missing Authorization header.")

    payload = jwt_service.decode_token(credentials.credentials, expected_type="access")
    return CurrentUser(user_id=UUID(payload["sub"]), role=payload["role"])


def require_role(*allowed_roles: str) -> Callable[[CurrentUser], CurrentUser]:
    """Dependency factory: require_role("admin") for admin-only routes
    like POST /chaos/inject (Blueprint v2 Section 2.4: "JWT + Admin").

    Composes with get_current_user rather than duplicating token
    verification — role-gated routes still go through the same JWT
    check, this only adds the permission check on top.
    """

    def _check(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current_user.role not in allowed_roles:
            raise ForbiddenError(
                message=(
                    f"Role '{current_user.role}' is not permitted to "
                    "access this endpoint."
                )
            )
        return current_user

    return _check


def _hash_api_key(raw_key: str) -> str:
    """SHA-256, per Blueprint v2 Section 2.5: "Keys hashed with SHA-256
    before storage." Comparing hashes, never the raw key, matches the
    same principle as never storing plaintext secrets (R-51)."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


async def require_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> str:
    """Verifies the X-API-Key header for POST /services/:id/metrics
    (Blueprint v2 Section 2.4: "API Key" auth, service_agent role).

    TECH DEBT: AUTH-002 — per-service API keys aren't stored anywhere
    yet (no `api_key_hash` column exists on the services table, and the
    Blueprint's locked six-table schema, Section 2.3, doesn't list one
    either — the same category of gap as the missing users table,
    flagged rather than silently worked around). Until that column
    exists, this checks the presented key's SHA-256 hash against a
    single shared METRICS_API_KEY from settings rather than a per-
    service key lookup — a real but intentionally narrower mechanism
    than the Blueprint's per-service design, sufficient to prove the
    auth boundary works, not a claim that per-service keys are done.
    Add the column and switch to a real per-service lookup before this
    goes to production with more than one service agent.
    """
    if x_api_key is None:
        raise UnauthorizedError(message="Missing X-API-Key header.")

    if not settings.METRICS_API_KEY:
        # Fail closed, not open: an unconfigured shared secret must
        # never mean "accept any key" (R-51/A02 — the whole point of
        # this check is to keep unauthenticated agents out).
        raise UnauthorizedError(message="API key auth is not configured.")

    if _hash_api_key(x_api_key) != _hash_api_key(settings.METRICS_API_KEY):
        raise UnauthorizedError(message="Invalid API key.")

    return x_api_key
