"""Business logic for authentication (Blueprint v2 Section 2.5).

Orchestrates: Google code exchange -> create/update user -> issue JWT
pair. Routes call this, never the repository or jwt_service directly
(R-70: route -> service -> repository -> database).
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

import redis
from sqlalchemy.orm import Session

from app.auth import jwt_service, token_blacklist
from app.auth.google_oauth import exchange_code_for_userinfo
from app.auth.models import User
from app.auth.repository import UserRepository
from app.shared.constants import ROLE_ADMIN, ROLE_ENGINEER
from app.shared.errors import UnauthorizedError
from app.shared.logging import logger


class AuthService:
    """Business logic for Google OAuth sign-in and JWT refresh."""

    def __init__(self, db: Session, redis_client: redis.Redis) -> None:
        self.repo = UserRepository(db)
        self.redis_client = redis_client

    def _get_or_create_user(
        self, *, google_sub: str, email: str, name: Optional[str]
    ) -> User:
        """Creates the user on first sign-in, updates profile fields on
        every subsequent one (Blueprint v2 Section 2.5: "create/update
        user in PostgreSQL").

        The very first user ever created is promoted to admin
        automatically — the automated equivalent of the Blueprint's
        "First registered user, manually promoted" (Section 2.5's RBAC
        table). Every user after that defaults to engineer.
        """
        existing = self.repo.get_by_google_sub(google_sub)
        if existing is not None:
            return self.repo.update_profile(existing, email=email, name=name)

        is_first_user = self.repo.count_all() == 0
        role = ROLE_ADMIN if is_first_user else ROLE_ENGINEER
        user = self.repo.create(
            google_sub=google_sub, email=email, name=name, role=role
        )
        logger.info(
            "auth.user_created",
            user_id=str(user.id),
            role=role,
            is_first_user=is_first_user,
        )
        return user

    def _issue_token_pair(self, user: User) -> tuple[str, str]:
        """Issues an access + refresh token pair for a user, registering
        the refresh token's jti in Redis so it can later be blacklisted
        on rotation or explicit revoke."""
        access_token = jwt_service.create_access_token(
            user_id=user.id, role=user.role  # type: ignore[arg-type]  # TYPE-002
        )
        refresh_token, _jti, _expires_at = jwt_service.create_refresh_token(
            user_id=user.id, role=user.role  # type: ignore[arg-type]  # TYPE-002
        )
        return access_token, refresh_token

    async def login_with_google(self, code: str) -> tuple[str, str, User]:
        """Full Google sign-in flow. Returns (access_token, refresh_token, user)."""
        userinfo = await exchange_code_for_userinfo(code)
        user = self._get_or_create_user(
            google_sub=userinfo["sub"],
            email=userinfo["email"],
            name=userinfo.get("name"),
        )
        access_token, refresh_token = self._issue_token_pair(user)
        return access_token, refresh_token, user

    def refresh(self, refresh_token: str, *, revoke: bool = False) -> tuple[str, str]:
        """Verifies a refresh token, blacklists it, and issues a new pair
        (rotation — Blueprint v2 Section 2.5's refresh-token design).

        If `revoke` is true, blacklists the token and stops — this is
        the "/auth/logout folded into /auth/refresh accepting a revoke
        flag" behavior from Blueprint v2 Section 2.4's WHY note. Raises
        UnauthorizedError if the token is expired, tampered, the wrong
        type, or already blacklisted (reused after rotation/logout).
        """
        payload = jwt_service.decode_token(refresh_token, expected_type="refresh")
        jti = payload["jti"]

        if token_blacklist.is_blacklisted(self.redis_client, jti=jti):
            raise UnauthorizedError(
                message="Refresh token has been revoked.", code="TOKEN_EXPIRED"
            )

        expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
        token_blacklist.blacklist_token(
            self.redis_client, jti=jti, expires_at=expires_at
        )

        if revoke:
            return "", ""

        user = self.repo.get_by_id(UUID(payload["sub"]))
        if user is None:
            raise UnauthorizedError(
                message="User no longer exists.", code="TOKEN_INVALID"
            )
        return self._issue_token_pair(user)
