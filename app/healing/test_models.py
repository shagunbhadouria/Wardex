"""Tests for the Remediation model (Rule R-44, R-17, R-45)."""

import uuid

import pytest
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.healing.models import Remediation
from app.incident_analysis.models import Incident
from app.services.models import Service


def _make_incident(
    db_session: Session, name: str = "remediation-test-service"
) -> Incident:
    svc = Service(name=name)
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)

    incident = Incident(service_id=svc.id, severity="high")
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)
    return incident


def test_remediation_requires_a_real_incident_id(db_session: Session) -> None:
    remediation = Remediation(
        incident_id=uuid.uuid4(),
        action_type="container_restart",
        gate1_passed=True,
        gate2_passed=True,
        gate3_passed=True,
    )
    db_session.add(remediation)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_remediation_insert_with_required_fields(db_session: Session) -> None:
    incident = _make_incident(db_session)

    remediation = Remediation(
        incident_id=incident.id,
        action_type="container_restart",
        gate1_passed=True,
        gate2_passed=True,
        gate3_passed=False,
    )
    db_session.add(remediation)
    db_session.commit()
    db_session.refresh(remediation)

    assert remediation.id is not None
    assert remediation.executed is False  # default, since gate3 failed
    assert remediation.success is None
    assert remediation.recovery_time_seconds is None
    assert remediation.executed_at is not None


def test_gate3_count_query_pattern(db_session: Session) -> None:
    """Exercises the exact query Gate 3 runs (Blueprint 2.3):
    SELECT COUNT(*) FROM remediations WHERE action_type = ? AND success = true
    """
    # Unique service name: the table can hold real rows from a live run.
    incident = _make_incident(
        db_session, name=f"gate3-test-service-{uuid.uuid4().hex[:8]}"
    )

    # Two successful container_restarts, one failed, one different action type.
    for success_value in (True, True, False):
        db_session.add(
            Remediation(
                incident_id=incident.id,
                action_type="container_restart",
                gate1_passed=True,
                gate2_passed=True,
                gate3_passed=True,
                executed=True,
                success=success_value,
            )
        )
    db_session.add(
        Remediation(
            incident_id=incident.id,
            action_type="resource_scale_up",
            gate1_passed=True,
            gate2_passed=True,
            gate3_passed=True,
            executed=True,
            success=True,
        )
    )
    db_session.commit()

    count = (
        db_session.query(func.count(Remediation.id))
        .join(Incident, Incident.id == Remediation.incident_id)
        .filter(
            Incident.service_id == incident.service_id,
            Remediation.action_type == "container_restart",
            Remediation.success.is_(True),
        )
        .scalar()
    )

    assert count == 2
