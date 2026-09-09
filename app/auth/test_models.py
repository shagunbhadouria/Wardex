"""Tests for the User model (Rule R-44, R-17, R-45).

Requires a real Postgres with the `users` table migrated — run
`alembic upgrade head` before this test file, same as CI does.
"""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import User


def test_user_gets_uuid_and_defaults_on_insert(db_session: Session) -> None:
    user = User(google_sub="sub-defaults-test", email="defaults@example.com")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.id is not None
    assert user.role == "engineer"
    assert user.is_active is True
    assert user.created_at is not None
    assert user.updated_at is not None


def test_user_google_sub_must_be_unique(db_session: Session) -> None:
    db_session.add(User(google_sub="dup-sub", email="a@example.com"))
    db_session.commit()

    db_session.add(User(google_sub="dup-sub", email="b@example.com"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_user_role_can_be_overridden(db_session: Session) -> None:
    user = User(google_sub="admin-sub-test", email="admin@example.com", role="admin")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.role == "admin"


def test_user_name_is_nullable(db_session: Session) -> None:
    """Google's userinfo response can omit `name` — must not be a
    required column (google_oauth.py's GoogleUserInfo types it Optional
    for exactly this reason)."""
    user = User(google_sub="no-name-sub", email="noname@example.com", name=None)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.name is None
