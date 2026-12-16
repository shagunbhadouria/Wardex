"""Tests for the three-gate evaluation (Rule R-44, R-102, R-100)."""

from sqlalchemy.orm import Session

from app.config import settings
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


def test_gate1_is_strict_at_the_configured_threshold(
    db_session: Session,
) -> None:
    """Boundary: confidence EXACTLY at the threshold fails Gate 1 (`>`)."""
    incident = _make_incident(
        db_session,
        name="gate1-boundary",
        confidence=settings.CONFIDENCE_GATE_THRESHOLD,
    )
    result = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert result.gate1_passed is False


def test_gate3_passes_at_exactly_the_minimum_count(
    db_session: Session,
) -> None:
    """Boundary: exactly MIN_HEALING_SUCCESSES passes Gate 3 (`>=`)."""
    incident = _make_incident(db_session, name="gate3-boundary")
    _seed_successes(
        db_session, incident, settings.MIN_HEALING_SUCCESSES, "container_restart"
    )
    result = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert result.gate3_passed is True


def test_gate3_fails_one_below_the_minimum(db_session: Session) -> None:
    incident = _make_incident(db_session, name="gate3-boundary-low")
    _seed_successes(
        db_session,
        incident,
        settings.MIN_HEALING_SUCCESSES - 1,
        "container_restart",
    )
    result = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert result.gate3_passed is False


def test_unverified_attempts_do_not_count_towards_gate3(
    db_session: Session,
) -> None:
    """P8-1: an executed attempt with success NULL proves nothing."""
    incident = _make_incident(db_session, name="gate3-unverified")
    for _ in range(settings.MIN_HEALING_SUCCESSES):
        db_session.add(
            Remediation(
                incident_id=incident.id,  # type: ignore[arg-type]
                action_type="container_restart",
                gate1_passed=True,
                gate2_passed=True,
                gate3_passed=True,
                executed=True,
                success=None,
            )
        )
    db_session.commit()
    result = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert result.gate3_passed is False


def test_seed_history_is_the_documented_way_out_of_the_cold_start(
    db_session: Session,
) -> None:
    """P8-2 / D6: empty history blocks Gate 3; labelled seed history opens it."""
    # `_seed` writes through the test session, so the rollback at the end of
    # this test removes every seeded row (no pollution of the shared DB).
    from app.shared.seed import _seed

    fresh = _make_incident(db_session, name="cold-start")
    blocked = evaluate_gates(
        db_session, incident=fresh, action_type="container_restart"
    )
    assert blocked.gate3_passed is False

    demo_service = _seed(db_session)
    history = Incident(
        service_id=demo_service.id,
        severity="high",
        anomaly_type="cpu_spike",
        confidence_score=0.95,
        remediation_action="container_restart",
        status="diagnosed",
    )
    db_session.add(history)
    db_session.commit()
    opened = evaluate_gates(
        db_session, incident=history, action_type="container_restart"
    )
    assert opened.gate3_passed is True
    assert opened.executed is True


def test_risk_class_covers_all_recommended_actions() -> None:
    assert ACTION_RISK_CLASS["container_restart"] == "LOW"
    assert ACTION_RISK_CLASS["resource_scale_up"] == "MED"
    assert ACTION_RISK_CLASS["alert_escalation"] == "LOW"
