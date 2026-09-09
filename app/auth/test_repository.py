"""Tests for UserRepository (Rule R-44, R-17, R-45).

Requires a real Postgres with the `users` table migrated.
"""

from uuid import uuid4

from sqlalchemy.orm import Session

from app.auth.repository import UserRepository


def test_get_by_google_sub_returns_none_when_absent(db_session: Session) -> None:
    repo = UserRepository(db_session)
    assert repo.get_by_google_sub("nonexistent-sub") is None


def test_create_and_get_by_google_sub(db_session: Session) -> None:
    repo = UserRepository(db_session)
    created = repo.create(
        google_sub="repo-test-sub", email="repo@example.com", name="Repo Test",
        role="engineer",
    )

    fetched = repo.get_by_google_sub("repo-test-sub")
    assert fetched is not None
    assert fetched.id == created.id
    assert fetched.email == "repo@example.com"


def test_get_by_id_returns_none_for_random_uuid(db_session: Session) -> None:
    repo = UserRepository(db_session)
    assert repo.get_by_id(uuid4()) is None


def test_count_all_reflects_created_users(db_session: Session) -> None:
    repo = UserRepository(db_session)
    baseline = repo.count_all()

    repo.create(
        google_sub="count-test-1", email="c1@example.com", name=None, role="engineer"
    )
    repo.create(
        google_sub="count-test-2", email="c2@example.com", name=None, role="engineer"
    )

    assert repo.count_all() == baseline + 2


def test_update_profile_changes_email_and_name_not_role(db_session: Session) -> None:
    repo = UserRepository(db_session)
    user = repo.create(
        google_sub="update-test-sub", email="old@example.com", name="Old Name",
        role="admin",
    )

    updated = repo.update_profile(user, email="new@example.com", name="New Name")

    assert updated.email == "new@example.com"
    assert updated.name == "New Name"
    assert updated.role == "admin"  # unchanged — role is an admin action
