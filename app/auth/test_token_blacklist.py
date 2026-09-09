"""Tests for token_blacklist (Rule R-44, R-45).

Requires a real Redis — the same instance app.shared.redis_client
connects to (REDIS_URL from the environment).
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.auth import token_blacklist
from app.shared.redis_client import redis_client


def test_token_not_blacklisted_by_default() -> None:
    jti = str(uuid4())
    assert token_blacklist.is_blacklisted(redis_client, jti=jti) is False


def test_blacklist_token_marks_it_blacklisted() -> None:
    jti = str(uuid4())
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

    token_blacklist.blacklist_token(redis_client, jti=jti, expires_at=expires_at)

    assert token_blacklist.is_blacklisted(redis_client, jti=jti) is True


def test_blacklist_entry_has_a_ttl_not_permanent() -> None:
    """Confirms the entry expires from Redis rather than sitting forever
    — the module's own docstring states this is the design; verify it
    actually sets a TTL, not just a plain SET."""
    jti = str(uuid4())
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

    token_blacklist.blacklist_token(redis_client, jti=jti, expires_at=expires_at)

    ttl = redis_client.ttl(f"refresh_blacklist:{jti}")
    assert 0 < ttl <= 300


def test_blacklist_token_with_past_expiry_still_sets_minimum_ttl() -> None:
    """expires_at in the past (e.g. a clock-skew edge case) must not
    crash or set a negative/zero TTL, which Redis would reject —
    blacklist_token's `max(1, ...)` guard exists for exactly this."""
    jti = str(uuid4())
    expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)

    token_blacklist.blacklist_token(redis_client, jti=jti, expires_at=expires_at)

    assert token_blacklist.is_blacklisted(redis_client, jti=jti) is True
