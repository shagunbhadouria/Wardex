"""Tests for healing service wiring (Rule R-44, R-102)."""

from unittest.mock import patch

from sqlalchemy.orm import Session

from app.healing.models import Remediation
from app.healing.service import evaluate_and_execute
from app.incident_analysis.models import Incident, LlmCallLog
from app.services.repository import ServiceRepository


def _make_incident(
    db_session: Session,
    *,
    name: str,
    confidence: float = 0.9,
    action: str = "container_restart",
) -> Incident:
    svc = ServiceRepository(db_session).create(
        name=name, environment="production"
    )
    incident = Incident(
        service_id=svc.id,
        severity="high",
        anomaly_type="cpu_spike",
        confidence_score=confidence,
        remediation_action=action,
        status="diagnosed",
    )
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)
    return incident


def test_healing_failure_does_not_discard_the_stored_diagnosis(
    db_session: Session,
) -> None:
    """P8-4: healing gets its own transaction after the diagnosis commit."""
    incident = _make_incident(db_session, name="svc-p8-4")
    incident.root_cause = "stored diagnosis"  # type: ignore[assignment]
    log = LlmCallLog(
        incident_id=incident.id,
        stage="analysis",
        model="test-model",
        prompt_tokens=10,
        completion_tokens=5,
        latency_ms=100,
        success=True,
    )
    db_session.add(log)
    db_session.commit()
    with patch(
        "app.healing.service.evaluate_gates", side_effect=RuntimeError("boom")
    ):
        assert evaluate_and_execute(db_session, incident=incident) is None
    stored = (
        db_session.query(Incident).filter(Incident.id == incident.id).one()
    )
    assert stored.root_cause == "stored diagnosis"
    assert stored.confidence_score == 0.9
    # The rest of the diagnosis's stored rows must survive too.
    stored_log = (
        db_session.query(LlmCallLog).filter(LlmCallLog.id == log.id).one()
    )
    assert stored_log.success is True


def test_no_action_returns_none(db_session: Session) -> None:
    incident = _make_incident(db_session, name="svc-no-action", action="x")
    incident.remediation_action = None  # type: ignore[assignment]
    db_session.commit()
    assert evaluate_and_execute(db_session, incident=incident) is None


def test_blocked_gates_record_row_without_execution(
    db_session: Session,
) -> None:
    incident = _make_incident(db_session, name="svc-blocked", confidence=0.2)
    with patch("app.healing.service.publish_event", return_value=True):
        row = evaluate_and_execute(
            db_session, incident=incident, service_name="api"
        )
    assert row is not None
    assert row.gate1_passed is False
    assert row.executed is False
    assert row.success is None


def test_passing_gates_execute_and_publish(db_session: Session) -> None:
    incident = _make_incident(db_session, name="svc-passing")
    for _ in range(3):
        db_session.add(
            Remediation(
                incident_id=incident.id,  # type: ignore[arg-type]
                action_type="container_restart",
                gate1_passed=True,
                gate2_passed=True,
                gate3_passed=True,
                executed=True,
                success=True,
            )
        )
    db_session.commit()

    with patch("app.healing.service.publish_event", return_value=True) as pub:
        with patch(
            "app.healing.service.execute_remediation", return_value=True
        ):
            with patch(
                "app.healing.service.schedule_recovery_check"
            ) as scheduled:
                row = evaluate_and_execute(
                    db_session, incident=incident, service_name="api"
                )
    assert row is not None
    assert row.executed is True
    # P8-1: success stays NULL until the recovery check verifies it.
    assert row.success is None
    scheduled.assert_called_once_with(str(row.id))
    pub.assert_called_once()
    assert pub.call_args[0][0] == "healing_action"


def test_operator_action_keeps_executed_false_in_row_and_event(
    db_session: Session,
) -> None:
    incident = _make_incident(
        db_session, name="svc-operator", action="alert_escalation"
    )
    for _ in range(3):
        db_session.add(
            Remediation(
                incident_id=incident.id,  # type: ignore[arg-type]
                action_type="alert_escalation",
                gate1_passed=True,
                gate2_passed=True,
                gate3_passed=True,
                executed=True,
                success=True,
            )
        )
    db_session.commit()

    with patch("app.healing.service.publish_event", return_value=True) as pub:
        with patch(
            "app.healing.service.schedule_recovery_check"
        ) as scheduled:
            row = evaluate_and_execute(
                db_session, incident=incident, service_name="api"
            )
    assert row is not None
    assert row.gate1_passed is True
    assert row.gate2_passed is True
    assert row.gate3_passed is True
    assert row.executed is False
    scheduled.assert_not_called()
    payload = pub.call_args[0][1]
    assert payload["executed"] is False
