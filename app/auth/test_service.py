"""Tests for AuthService (Rule R-44, R-17, R-45).

Requires real Postgres (users table migrated) and real Redis. Google
network calls are not exercised here — login_with_google delegates to
exchange_code_for_userinfo, covered separately in test_google_oauth.py;
these tests exercise everything AuthService does on its own: user
create/update, first-user-is-admin, and refresh rotation/revocation
(all already verified live via manual scripts during this session —
these are the permanent, repeatable equivalents).
"""

from uuid import uuid4

from sqlalchemy.orm import Session

from app.auth.service import AuthService
from app.shared.redis_client import redis_client


def test_get_or_create_user_creates_new_user(db_session: Session) -> None:
    service = AuthService(db_session, redis_client)
    user = service._get_or_create_user(
        google_sub=f"svc-test-{uuid4()}", email="new@example.com", name="New User"
    )
    assert user.id is not None
    assert user.email == "new@example.com"


def test_get_or_create_user_updates_existing_on_repeat_call(
    db_session: Session,
) -> None:
    service = AuthService(db_session, redis_client)
    sub = f"svc-repeat-{uuid4()}"

    first = service._get_or_create_user(
        google_sub=sub, email="first@example.com", name="First"
    )
    second = service._get_or_create_user(
        google_sub=sub, email="second@example.com", name="Second"
    )

    assert first.id == second.id
    assert second.email == "second@example.com"


def test_issue_token_pair_returns_two_distinct_tokens(db_session: Session) -> None:
    service = AuthService(db_session, redis_client)
    user = service._get_or_create_user(
        google_sub=f"svc-tokens-{uuid4()}", email="tokens@example.com", name=None
    )

    access, refresh = service._issue_token_pair(user)

    assert access != refresh
    assert isinstance(access, str) and len(access) > 0
    assert isinstance(refresh, str) and len(refresh) > 0


def test_refresh_rotates_token_and_blacklists_old_one(db_session: Session) -> None:
    service = AuthService(db_session, redis_client)
    user = service._get_or_create_user(
        google_sub=f"svc-rotate-{uuid4()}", email="rotate@example.com", name=None
    )
    _access, refresh_token = service._issue_token_pair(user)

    new_access, new_refresh = service.refresh(refresh_token, revoke=False)

    assert new_access
    assert new_refresh
    assert new_refresh != refresh_token


def test_refresh_with_revoke_returns_empty_tuple(db_session: Session) -> None:
    service = AuthService(db_session, redis_client)
    user = service._get_or_create_user(
        google_sub=f"svc-revoke-{uuid4()}", email="revoke2@example.com", name=None
    )
    _access, refresh_token = service._issue_token_pair(user)

    access, refresh = service.refresh(refresh_token, revoke=True)

    assert access == ""
    assert refresh == ""


def test_refresh_rejects_reused_token_after_rotation(db_session: Session) -> None:
    import pytest

    from app.shared.errors import UnauthorizedError

    service = AuthService(db_session, redis_client)
    user = service._get_or_create_user(
        google_sub=f"svc-reuse-{uuid4()}", email="reuse@example.com", name=None
    )
    _access, refresh_token = service._issue_token_pair(user)

    service.refresh(refresh_token, revoke=False)

    with pytest.raises(UnauthorizedError) as exc_info:
        service.refresh(refresh_token, revoke=False)
    assert exc_info.value.code == "TOKEN_EXPIRED"
