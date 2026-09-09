"""Google OAuth 2.0 code exchange (Blueprint v2 Section 2.5).

Flow: user clicks Sign in with Google -> Google returns an authorization
code -> POST /auth/google exchanges it for user info -> create/update
user in PostgreSQL -> issue JWT access + refresh tokens.

This module owns only the "exchange code for user info" step — the
create/update-user and token-issuance steps live in AuthService
(auth/service.py), which calls this and then UserRepository/jwt_service.
Kept separate so the Google-specific HTTP boundary is the one thing
mocked in tests (R-102: "Mock the LLM. Test every behavior path" applies
equally to any external API, not just an LLM provider).

TECH DEBT: AUTH-001 — this sandbox's network egress allowlist does not
include accounts.google.com or www.googleapis.com (confirmed via a live
request during this session: host_not_allowed), so this exchange has
never been run against Google's real endpoints, only verified against
Authlib's documented client API and covered by tests that mock this
module's own httpx call. Verify against a real Google OAuth app (test
client ID/secret in Google Cloud Console) before relying on this in
staging or production.
"""

from typing import TypedDict

from authlib.integrations.httpx_client import AsyncOAuth2Client

from app.config import settings
from app.shared.errors import UnauthorizedError

GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_ENDPOINT = "https://www.googleapis.com/oauth2/v3/userinfo"
GOOGLE_REDIRECT_URI = "postmessage"  # Google's documented value for the
# "authorization code from a client-side flow, no separate redirect
# page" case (Blueprint 2.5 describes exactly this: the frontend gets
# the code directly from Google's client library and POSTs it straight
# to /auth/google, no server-side redirect round trip). Not a secret.


class GoogleUserInfo(TypedDict):
    """Fields actually used from Google's userinfo response.

    Google's response has more fields (locale, email_verified, etc.) —
    only what auth/service.py needs to create/update a User row.
    """

    sub: str
    email: str
    name: str | None


async def exchange_code_for_userinfo(code: str) -> GoogleUserInfo:
    """Exchanges a Google OAuth authorization code for the signed-in
    user's profile info.

    Raises UnauthorizedError (401, INVALID_OAUTH_CODE — matching the
    error code the locked API contract, Blueprint v2 Section 2.4,
    assigns to POST /auth/google) if the code is invalid, expired, or
    already used, or if Google's userinfo response is missing the
    fields this app requires.
    """
    client = AsyncOAuth2Client(
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
    )
    try:
        await client.fetch_token(
            GOOGLE_TOKEN_ENDPOINT,
            code=code,
            grant_type="authorization_code",
            redirect_uri=GOOGLE_REDIRECT_URI,
        )
        response = await client.get(GOOGLE_USERINFO_ENDPOINT)
    except Exception as exc:
        # Authlib raises its own OAuthError subclasses, and httpx raises
        # its own exceptions on transport failure — both collapse to the
        # same client-facing outcome per the locked contract (401
        # INVALID_OAUTH_CODE), so caught broadly here rather than
        # enumerating every library-specific exception type by name.
        raise UnauthorizedError(
            message="Google OAuth code exchange failed.",
            code="INVALID_OAUTH_CODE",
        ) from exc
    finally:
        await client.aclose()

    if response.status_code != 200:
        raise UnauthorizedError(
            message="Google rejected the userinfo request.",
            code="INVALID_OAUTH_CODE",
        )

    data = response.json()
    sub = data.get("sub")
    email = data.get("email")
    if not sub or not email:
        raise UnauthorizedError(
            message="Google userinfo response missing required fields.",
            code="INVALID_OAUTH_CODE",
        )

    return GoogleUserInfo(sub=sub, email=email, name=data.get("name"))
