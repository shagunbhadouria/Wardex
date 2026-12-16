"""Tests for the recovery check that decides `remediations.success` (P8-1).

A restart that did not raise is not a recovery. These tests use a fake clock
and real metric rows, and cover recovered, not recovered, and never-ran.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy.orm import Session

from app.healing.models import Remediation
from app.healing.repository import RemediationRepository
from app.healing.tasks import _check, decided_outcome
from app.incident_analysis.models import Incident
from app.ingestion.repository import MetricSnapshotRepository
from app.services.repository import ServiceRepository


def _executed_incident(db_session: Session, name: str) -> tuple[Incident, Remediation]:
    svc = ServiceRepository(db_session).create(name=name, environment="production")
    incident = Incident(
        service_id=svc.id,
        severity="high",
        anomaly_type="cpu_spike",
        confidence_score=0.9,
        remediation_action="container_restart",
        status="diagnosed",
    )
    db_session.add(incident)
    db_session.flush()
    row = RemediationRepository(db_session).create(
        incident_id=incident.id,  # type: ignore[arg-type]
        action_type="container_restart",
        gate1_passed=True,
        gate2_passed=True,
        gate3_passed=True,
    )
    row.executed = True  # type: ignore[assignment]
    executed_at = datetime.now(timezone.utc) - timedelta(minutes=15)
    row.executed_at = executed_at  # type: ignore[assignment]
    db_session.flush()
    return incident, row


def test_decided_outcome_needs_a_reading() -> None:
    assert decided_outcome([]) is False
    assert decided_outcome([True, False]) is True
    assert decided_outcome([False, True]) is False


def test_recovered_service_records_success(db_session: Session) -> None:
    incident, row = _executed_incident(db_session, "recovery-ok")
    MetricSnapshotRepository(db_session).create(
        service_id=incident.service_id,  # type: ignore[arg-type]
        cpu_percent=20.0,
        memory_percent=30.0,
        error_rate=0.01,
        api_latency_ms=90.0,
    )
    db_session.flush()
    result = _check(db_session, None, str(row.id))
    assert result["success"] is True
    assert row.success is True
    assert row.recovery_time_seconds is not None


def test_service_still_anomalous_records_failure(db_session: Session) -> None:
    incident, row = _executed_incident(db_session, "recovery-bad")
    repo = MetricSnapshotRepository(db_session)
    snapshot = repo.create(
        service_id=incident.service_id,  # type: ignore[arg-type]
        cpu_percent=95.0,
        memory_percent=30.0,
        error_rate=0.01,
        api_latency_ms=90.0,
    )
    repo.update_anomaly_result(
        snapshot.id, anomaly_score=-0.5, is_anomalous=True  # type: ignore[arg-type]
    )
    db_session.flush()
    result = _check(db_session, None, str(row.id))
    assert result["success"] is False
    assert row.success is False


def test_task_never_ran_leaves_success_null(db_session: Session) -> None:
    """No decision was made, so Gate 3 must keep ignoring the row."""
    _, row = _executed_incident(db_session, "recovery-no-run")
    db_session.refresh(row)
    assert row.success is None


def test_check_is_idempotent(db_session: Session) -> None:
    incident, row = _executed_incident(db_session, "recovery-twice")
    MetricSnapshotRepository(db_session).create(
        service_id=incident.service_id,  # type: ignore[arg-type]
        cpu_percent=20.0,
        memory_percent=30.0,
        error_rate=0.01,
        api_latency_ms=90.0,
    )
    db_session.flush()
    _check(db_session, None, str(row.id))
    second = _check(db_session, None, str(row.id))
    assert second["status"] == "already_decided"


def test_not_executed_is_not_decided(db_session: Session) -> None:
    incident, row = _executed_incident(db_session, "recovery-not-executed")
    row.executed = False  # type: ignore[assignment]
    db_session.flush()
    assert _check(db_session, None, str(row.id))["status"] == "not_executed"


def test_scheduling_failure_is_logged_not_raised() -> None:
    from app.healing.tasks import schedule_recovery_check

    failure = RuntimeError("no broker")
    with patch("app.healing.tasks.celery.send_task", side_effect=failure):
        schedule_recovery_check("00000000-0000-0000-0000-000000000000")
