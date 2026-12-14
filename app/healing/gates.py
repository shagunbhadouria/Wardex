"""Three-gate self-healing evaluation (Blueprint v2 2.3, Rule R-100).

Gate 1: confidence > CONFIDENCE_GATE_THRESHOLD (0.82)
Gate 2: action risk class is LOW or MED (never HIGH)
Gate 3: COUNT of successful executions >= MIN_HEALING_SUCCESSES (3),
        filtered by same service and anomaly_type via incidents join.

All three must pass for execution. This module only evaluates gates;
execution lives in executor.py.
"""

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import settings
from app.healing.models import Remediation
from app.healing.repository import RemediationRepository
from app.incident_analysis.models import Incident
from app.shared.constants import HIGH_RISK_ACTIONS

#: Risk classification per action_type (Blueprint 2.3 / R-100).
#: container_restart and resource_scale_up are safe to auto-execute;
#: alert_escalation is LOW risk (notification only). Actions in
#: HIGH_RISK_ACTIONS never pass Gate 2.
ACTION_RISK_CLASS: dict[str, str] = {
    "container_restart": "LOW",
    "resource_scale_up": "MED",
    "alert_escalation": "LOW",
}


@dataclass(frozen=True)
class GateResult:
    """Result of the three-gate evaluation for one incident."""

    gate1_passed: bool
    gate2_passed: bool
    gate3_passed: bool
    executed: bool
    remediation_id: Optional[UUID] = None

    @property
    def all_passed(self) -> bool:
        return self.gate1_passed and self.gate2_passed and self.gate3_passed


def count_successful_remediations(
    db: Session,
    *,
    service_id: UUID,
    anomaly_type: Optional[str],
    action_type: str,
) -> int:
    """Gate 3 COUNT query: successful remediations for same service+anomaly.

    Joins remediations -> incidents to filter by service_id and
    anomaly_type. Returns 0 when anomaly_type is None (no comparable
    history to match against).
    """
    if anomaly_type is None:
        return 0
    count = (
        db.query(Remediation)
        .join(Incident, Remediation.incident_id == Incident.id)
        .filter(
            Remediation.action_type == action_type,
            Remediation.success.is_(True),
            Incident.service_id == service_id,
            Incident.anomaly_type == anomaly_type,
        )
        .count()
    )
    return int(count or 0)


def evaluate_gates(
    db: Session,
    *,
    incident: Incident,
    action_type: str,
) -> GateResult:
    """Evaluate the three gates for one diagnosed incident.

    Reads confidence and action from the incident row. Returns a
    GateResult without writing anything; caller persists via
    RemediationRepository.create().
    """
    confidence = float(incident.confidence_score or 0.0)
    gate1 = confidence > settings.CONFIDENCE_GATE_THRESHOLD

    risk_class = ACTION_RISK_CLASS.get(action_type, "HIGH")
    gate2 = risk_class in ("LOW", "MED") and action_type not in HIGH_RISK_ACTIONS

    service_id = incident.service_id  # type: ignore[attr-defined]
    anomaly = incident.anomaly_type  # type: ignore[attr-defined]
    successes = count_successful_remediations(
        db,
        service_id=service_id,  # type: ignore[arg-type]
        anomaly_type=anomaly,  # type: ignore[arg-type]
        action_type=action_type,
    )
    gate3 = successes >= settings.MIN_HEALING_SUCCESSES

    return GateResult(
        gate1_passed=gate1,
        gate2_passed=gate2,
        gate3_passed=gate3,
        executed=gate1 and gate2 and gate3,
    )


def persist_gate_result(
    db: Session,
    *,
    incident: Incident,
    action_type: str,
    result: GateResult,
) -> Remediation:
    """Write one remediations row for this evaluation (Phase 8)."""
    repo = RemediationRepository(db)
    row = repo.create(
        incident_id=incident.id,  # type: ignore[arg-type]
        action_type=action_type,
        gate1_passed=result.gate1_passed,
        gate2_passed=result.gate2_passed,
        gate3_passed=result.gate3_passed,
    )
    if result.executed:
        row.executed = True  # type: ignore[assignment]
        db.flush()
    return row
