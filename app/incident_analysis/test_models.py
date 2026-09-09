"""Tests for the Incident model (Rule R-44, R-17, R-45)."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.deployment_risk.models import Deployment
from app.incident_analysis.models import Incident
from app.services.models import Service


def _make_service(db_session: Session, name: str = "incident-test-service") -> Service:
    svc = Service(name=name)
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)
    return svc


def test_incident_requires_a_real_service_id(db_session: Session) -> None:
    incident = Incident(service_id=uuid.uuid4(), severity="high")
    db_session.add(incident)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_incident_insert_with_only_required_fields(db_session: Session) -> None:
    svc = _make_service(db_session)

    incident = Incident(service_id=svc.id, severity="high")
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)

    assert incident.id is not None
    assert incident.status == "open"
    assert incident.detected_at is not None
    assert incident.resolved_at is None
    assert incident.root_cause is None
    assert incident.postmortem is None


def test_incident_fingerprint_stores_arbitrary_json(db_session: Session) -> None:
    """fingerprint is used for the direct-SQL episodic retrieval filter
    (Blueprint 6.3) — must round-trip real JSON, not just a flat dict."""
    svc = _make_service(db_session, name="incident-test-service-2")

    incident = Incident(
        service_id=svc.id,
        severity="medium",
        fingerprint={
            "service": "payment-service",
            "error_type": "connection_timeout",
            "time_bucket": "2026-08-30T10:00",
        },
    )
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)

    assert incident.fingerprint["error_type"] == "connection_timeout"


def test_deployment_can_reference_a_real_incident(db_session: Session) -> None:
    """End-to-end proof the deferred FK (DB-003) actually connects the
    two tables correctly, not just that each table works in isolation."""
    svc = _make_service(db_session, name="incident-test-service-3")

    incident = Incident(service_id=svc.id, severity="high")
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)

    from datetime import datetime, timezone

    deployment = Deployment(
        service_id=svc.id,
        commit_sha="e" * 40,
        author_github="octocat",
        deployed_at=datetime.now(timezone.utc),
        outcome="incident",
        incident_id=incident.id,
    )
    db_session.add(deployment)
    db_session.commit()
    db_session.refresh(deployment)

    assert deployment.incident_id == incident.id
