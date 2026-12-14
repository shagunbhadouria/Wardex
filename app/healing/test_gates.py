"""Tests for the three-gate evaluation (Rule R-44, R-102, R-100)."""

from sqlalchemy.orm import Session

from app.healing.gates import (
    ACTION_RISK_CLASS,
    count_successful_remediations,
    evaluate_gates,
)
from app.healing.models import Remediation
from app.incident_analysis.models import Incident
from app.services.repository import ServiceRepository


def _make_incident(
    db_session: Session,
    *,
    name: str,
    confidence: float = 0.9,
    action: str = "container_restart",
    anomaly: str = "cpu_spike",
) -> Incident:
    svc = ServiceRepository(db_session).create(
        name=name, environment="production"
    )
    incident = Incident(
        service_id=svc.id,
        severity="high",
        anomaly_type=anomaly,
        confidence_score=confidence,
        remediation_action=action,
        status="diagnosed",
    )
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)
    return incident


def _seed_successes(
    db_session: Session, incident: Incident, count: int, action: str
) -> None:
    for _ in range(count):
        db_session.add(
            Remediation(
                incident_id=incident.id,  # type: ignore[arg-type]
                action_type=action,
                gate1_passed=True,
                gate2_passed=True,
                gate3_passed=True,
                executed=True,
                success=True,
            )
        )
    db_session.commit()


def test_gate1_fails_below_confidence_threshold(db_session: Session) -> None:
    incident = _make_incident(
        db_session, name="gate1-low", confidence=0.5
    )
    result = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert result.gate1_passed is False
    assert result.executed is False


def test_gate2_fails_for_high_risk_action(db_session: Session) -> None:
    incident = _make_incident(db_session, name="gate2-high")
    result = evaluate_gates(
        db_session, incident=incident, action_type="database_restart"
    )
    assert result.gate2_passed is False
    assert result.executed is False


def test_gate3_fails_without_enough_history(db_session: Session) -> None:
    incident = _make_incident(db_session, name="gate3-thin")
    _seed_successes(db_session, incident, 2, "container_restart")
    result = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert result.gate3_passed is False
    assert result.executed is False


def test_all_gates_pass_with_confidence_and_history(
    db_session: Session,
) -> None:
    incident = _make_incident(db_session, name="gates-ok")
    _seed_successes(db_session, incident, 3, "container_restart")
    result = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert result.gate1_passed is True
    assert result.gate2_passed is True
    assert result.gate3_passed is True
    assert result.executed is True


def test_gate3_count_is_scoped_to_service_and_anomaly(
    db_session: Session,
) -> None:
    incident = _make_incident(db_session, name="gate3-scope")
    other = _make_incident(
        db_session, name="gate3-scope-other", anomaly="memory_spike"
    )
    _seed_successes(db_session, other, 5, "container_restart")
    count = count_successful_remediations(
        db_session,
        service_id=incident.service_id,  # type: ignore[arg-type]
        anomaly_type="cpu_spike",
        action_type="container_restart",
    )
    assert count == 0


def test_risk_class_covers_all_recommended_actions() -> None:
    assert ACTION_RISK_CLASS["container_restart"] == "LOW"
    assert ACTION_RISK_CLASS["resource_scale_up"] == "MED"
    assert ACTION_RISK_CLASS["alert_escalation"] == "LOW"
