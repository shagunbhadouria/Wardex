"""Pydantic schemas for auth routes, matching Blueprint v2 Section 2.4."""

from typing import Optional

from pydantic import BaseModel


class GoogleAuthRequest(BaseModel):
    """Request body for POST /auth/google."""

    code: str


class RefreshTokenRequest(BaseModel):
    """Request body for POST /auth/refresh.

    `revoke`: Blueprint v2 Section 2.4's WHY note — "/auth/logout folded
    into /auth/refresh accepting a revoke flag rather than a dedicated
    endpoint." When true, blacklists the given refresh token and returns
    empty tokens rather than issuing a new pair.
    """

    refresh_token: str
    revoke: bool = False


class UserSummary(BaseModel):
    """Minimal user info returned alongside auth tokens."""

    id: str
    email: str
    role: str


class TokenResponse(BaseModel):
    """Response payload for both /auth/google and /auth/refresh."""

    token: str
    refresh_token: str
    user: Optional[UserSummary] = None
