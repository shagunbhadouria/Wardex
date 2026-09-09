"""Auth routes (Blueprint v2 Section 2.4).

Rate limits (20/min, 30/min) match the locked contract table exactly.
"""

import redis
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.auth.schemas import (
    GoogleAuthRequest,
    RefreshTokenRequest,
    TokenResponse,
    UserSummary,
)
from app.auth.service import AuthService
from app.database import get_db
from app.shared.rate_limit import limiter
from app.shared.redis_client import get_redis
from app.shared.types import ApiResponse

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/google",
    response_model=ApiResponse[TokenResponse],
    status_code=status.HTTP_200_OK,
    summary="Exchange Google OAuth code for tokens",
)
@limiter.limit("20/minute")
async def google_auth(
    request: Request,
    payload: GoogleAuthRequest,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
) -> ApiResponse[TokenResponse]:
    """Exchanges a Google OAuth code for a JWT access + refresh pair,
    creating or updating the user's record on every sign-in.

    Raises INVALID_OAUTH_CODE (401) via UnauthorizedError, caught by the
    existing SentinelError handler, if the code is invalid/expired or
    Google's response is missing required fields — matches the locked
    contract's documented error code for this endpoint exactly.
    """
    service = AuthService(db, redis_client)
    access_token, refresh_token, user = await service.login_with_google(payload.code)
    return ApiResponse[TokenResponse](
        success=True,
        data=TokenResponse(
            token=access_token,
            refresh_token=refresh_token,
            user=UserSummary(
                id=str(user.id),
                email=user.email,  # type: ignore[arg-type]  # TYPE-002
                role=user.role,  # type: ignore[arg-type]  # TYPE-002
            ),
        ),
    )


@router.post(
    "/refresh",
    response_model=ApiResponse[TokenResponse],
    status_code=status.HTTP_200_OK,
    summary="Refresh an expired access token, or revoke via the revoke flag",
)
@limiter.limit("30/minute")
async def refresh_token(
    request: Request,
    payload: RefreshTokenRequest,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
) -> ApiResponse[TokenResponse]:
    """Rotates a refresh token into a new access + refresh pair, or — if
    `revoke` is set — blacklists it and returns empty tokens (the
    "/auth/logout folded into /auth/refresh" behavior from Blueprint v2
    Section 2.4's WHY note).

    Raises TOKEN_EXPIRED (401) via UnauthorizedError if the refresh
    token is expired, already blacklisted (reused after rotation or a
    prior logout), or otherwise invalid — matches the locked contract's
    documented error code for this endpoint.
    """
    service = AuthService(db, redis_client)
    access_token, new_refresh_token = service.refresh(
        payload.refresh_token, revoke=payload.revoke
    )
    return ApiResponse[TokenResponse](
        success=True,
        data=TokenResponse(
            token=access_token, refresh_token=new_refresh_token, user=None
        ),
    )
