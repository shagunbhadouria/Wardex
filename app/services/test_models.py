"""Tests for the Service model (Rule R-44, R-17, R-45).

Requires a real Postgres with the `services` table migrated — run
`alembic upgrade head` before this test file, same as CI does.
"""

import time

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.services.models import Service


def test_service_gets_uuid_and_defaults_on_insert(db_session: Session) -> None:
    svc = Service(name="test-service-defaults")
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)

    assert svc.id is not None
    assert svc.environment == "production"
    assert svc.baseline_cpu == 0.0
    assert svc.baseline_memory == 0.0
    assert svc.baseline_error_rate == 0.0
    assert svc.created_at is not None
    assert svc.updated_at is not None


def test_service_name_must_be_unique(db_session: Session) -> None:
    db_session.add(Service(name="duplicate-name"))
    db_session.commit()

    db_session.add(Service(name="duplicate-name"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_service_environment_can_be_overridden(db_session: Session) -> None:
    svc = Service(name="staging-service", environment="staging")
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)

    assert svc.environment == "staging"


def test_service_updated_at_changes_on_update() -> None:
    """Deliberately does NOT use the db_session fixture.

    Root cause, verified: Postgres's now() returns the *enclosing
    transaction's* start time and stays constant for that transaction's
    full duration. db_session wraps each test in one outer transaction
    (by design — see conftest.py), so two now() calls inside the same
    test via that fixture are guaranteed byte-identical regardless of
    real wall-clock time between them. That's a property of the test
    harness, not a bug in the model — confirmed separately by running
    the same sequence against two genuinely independent transactions
    (each commit() here opens a fresh one), which is also how the model
    actually behaves in production, since each request is its own
    transaction.
    """
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        svc = Service(name="update-tracking-service-standalone")
        db.add(svc)
        db.commit()
        db.refresh(svc)
        original_updated_at = svc.updated_at

        time.sleep(0.01)
        # TECH DEBT: TYPE-001 — mypy sees Column[float] at the class
        # level vs plain float on instances; this is a known false
        # positive with declarative_base() + Column(), not a real bug.
        # Real fix is migrating models to SQLAlchemy 2.0 Mapped[]
        # typing — deferred since nothing else in the codebase uses it
        # yet (would be inconsistent to introduce only here).
        svc.baseline_cpu = 42.0  # type: ignore[assignment]
        db.commit()
        db.refresh(svc)

        assert svc.updated_at > original_updated_at
    finally:
        db.query(Service).filter(
            Service.name == "update-tracking-service-standalone"
        ).delete()
        db.commit()
        db.close()
