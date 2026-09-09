"""Tests for the Deployment model (Rule R-44, R-17, R-45)."""

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.deployment_risk.models import Deployment
from app.services.models import Service


def _make_service(db_session: Session, name: str = "deploy-test-service") -> Service:
    svc = Service(name=name)
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)
    return svc


def test_deployment_requires_a_real_service_id(db_session: Session) -> None:
    deployment = Deployment(
        service_id=uuid.uuid4(),  # no matching service
        commit_sha="a" * 40,
        author_github="octocat",
        deployed_at=datetime.now(timezone.utc),
    )
    db_session.add(deployment)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_deployment_insert_with_only_required_fields(db_session: Session) -> None:
    """The 6 XGBoost features + scoring fields must be genuinely optional
    at insert time — a webhook-receipt row exists before Phase 6 scores it."""
    svc = _make_service(db_session)

    deployment = Deployment(
        service_id=svc.id,
        commit_sha="b" * 40,
        author_github="octocat",
        deployed_at=datetime.now(timezone.utc),
    )
    db_session.add(deployment)
    db_session.commit()
    db_session.refresh(deployment)

    assert deployment.id is not None
    assert deployment.lines_changed is None
    assert deployment.risk_score is None
    assert deployment.outcome is None
    assert deployment.incident_id is None


def test_deployment_missing_deployed_at_is_rejected(db_session: Session) -> None:
    """deployed_at is NOT NULL with no default — must be supplied."""
    svc = _make_service(db_session, name="deploy-test-service-2")

    deployment = Deployment(
        service_id=svc.id,
        commit_sha="c" * 40,
        author_github="octocat",
        # deployed_at deliberately omitted
    )
    db_session.add(deployment)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_deployment_incident_id_fk_is_enforced(db_session: Session) -> None:
    """Was test_deployment_incident_id_has_no_fk_constraint_yet.

    Updated per that test's own docstring: TECH DEBT: DB-003 is now
    resolved (migration 6ce7fb2f0e38 added the FK once incidents
    existed), so incident_id now genuinely requires a real incidents
    row — this test flips from proving the gap to proving the fix.
    """
    svc = _make_service(db_session, name="deploy-test-service-3")

    deployment = Deployment(
        service_id=svc.id,
        commit_sha="d" * 40,
        author_github="octocat",
        deployed_at=datetime.now(timezone.utc),
        incident_id=uuid.uuid4(),  # does not correspond to any real row
    )
    db_session.add(deployment)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
