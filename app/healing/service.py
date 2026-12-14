"""Healing service: evaluate gates, execute, publish (Phase 8).

Called from the incident analysis task after diagnosis is stored.
Writes one remediations row per incident, executes the action only
when all three gates pass, and publishes the `healing_action` event
(Blueprint 2.4). Any failure here is logged, never raised — a broken
healing check must not mark the analysis failed.
"""

from typing import Optional

from sqlalchemy.orm import Session

from app.healing.executor import execute_remediation, record_success
from app.healing.gates import evaluate_gates, persist_gate_result
from app.healing.models import Remediation
from app.incident_analysis.models import Incident
from app.services.repository import ServiceRepository
from app.shared.events import HEALING_ACTION, publish_event
from app.shared.logging import logger


def evaluate_and_execute(
    db: Session,
    *,
    incident: Incident,
    service_name: Optional[str] = None,
) -> Optional[Remediation]:
    """Run the three gates for a diagnosed incident. None if no action."""
    action_type: Optional[str] = incident.remediation_action  # type: ignore[assignment]
    if not action_type:
        return None

    try:
        result = evaluate_gates(db, incident=incident, action_type=action_type)
        row = persist_gate_result(
            db, incident=incident, action_type=action_type, result=result
        )

        executed_ok = False
        if result.executed:
            name = service_name
            if name is None:
                svc = ServiceRepository(db).get_by_id(
                    incident.service_id,  # type: ignore[arg-type]
                )
                name = str(svc.name) if svc is not None else "api"
            executed_ok = execute_remediation(
                db, remediation=row, service_name=name
            )
            if executed_ok:
                # Phase 8 v1: a completed restart counts as success;
                # a 15-minute recovery check task would refine this.
                record_success(db, remediation=row, success=True)

        publish_event(
            HEALING_ACTION,
            {
                "incident_id": str(incident.id),
                "action_type": action_type,
                "gate1": result.gate1_passed,
                "gate2": result.gate2_passed,
                "gate3": result.gate3_passed,
                "executed": result.executed,
            },
        )
        logger.info(
            "healing.evaluated",
            incident_id=str(incident.id),
            action=action_type,
            gate1=result.gate1_passed,
            gate2=result.gate2_passed,
            gate3=result.gate3_passed,
            executed=result.executed,
        )
        return row
    except Exception as exc:  # noqa: BLE001 — healing must never fail analysis
        logger.error(
            "healing.evaluation_failed",
            incident_id=str(incident.id),
            error=str(exc),
        )
        db.rollback()
        return None
