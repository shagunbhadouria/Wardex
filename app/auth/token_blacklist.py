"""Refresh token blacklist, backed by Redis (Blueprint v2 Section 2.5).

A refresh token is blacklisted by its `jti` claim, not its full string —
smaller keys, and the token itself never needs to be stored or compared.
Blacklist entries expire from Redis at the same time the token itself
would have expired naturally; keeping a blacklisted jti around longer
than that is pure wasted memory; keeping it for less would let the
token become valid again right before its real expiry.
"""

from datetime import datetime, timezone

import redis

from app.shared.constants import REFRESH_TOKEN_BLACKLIST_PREFIX


def _key(jti: str) -> str:
    return f"{REFRESH_TOKEN_BLACKLIST_PREFIX}{jti}"


def blacklist_token(
    redis_client: redis.Redis, *, jti: str, expires_at: datetime
) -> None:
    """Marks a refresh token's jti as revoked until its natural expiry.

    Called on token rotation (Blueprint v2 Section 2.5's flow: refresh
    issues a new token pair, the old refresh token must not be replayable)
    and on explicit revocation via /auth/refresh's revoke flag.
    """
    now = datetime.now(timezone.utc)
    ttl_seconds = max(1, int((expires_at - now).total_seconds()))
    redis_client.setex(_key(jti), ttl_seconds, "1")


def is_blacklisted(redis_client: redis.Redis, *, jti: str) -> bool:
    return bool(redis_client.exists(_key(jti)))
