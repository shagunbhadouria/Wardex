"""Tests for ServiceRepository (Rule R-44, R-17, R-45)."""

from sqlalchemy.orm import Session

from app.services.repository import ServiceRepository


def test_create_and_get_by_id(db_session: Session) -> None:
    repo = ServiceRepository(db_session)
    created = repo.create(name="repo-test-service", environment="staging")

    fetched = repo.get_by_id(created.id)

    assert fetched is not None
    assert fetched.name == "repo-test-service"
    assert fetched.environment == "staging"


def test_get_by_id_returns_none_for_missing_service(db_session: Session) -> None:
    import uuid

    repo = ServiceRepository(db_session)
    assert repo.get_by_id(uuid.uuid4()) is None


def test_get_by_name(db_session: Session) -> None:
    repo = ServiceRepository(db_session)
    repo.create(name="repo-test-by-name", environment="production")

    fetched = repo.get_by_name("repo-test-by-name")

    assert fetched is not None
    assert fetched.environment == "production"


def test_list_all_returns_services_ordered_by_name(db_session: Session) -> None:
    repo = ServiceRepository(db_session)
    repo.create(name="zzz-repo-test", environment="production")
    repo.create(name="aaa-repo-test", environment="production")

    results = repo.list_all()
    names = [s.name for s in results if s.name in ("zzz-repo-test", "aaa-repo-test")]

    assert names == ["aaa-repo-test", "zzz-repo-test"]
