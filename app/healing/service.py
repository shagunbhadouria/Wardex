"""Healing service: evaluate gates, execute, publish (Phase 8).

Called from the incident analysis task after diagnosis is stored.
Writes one remediations row per incident, executes the action only
when all three gates pass, and publishes the `healing_action` event
(Blueprint 2.4). Any failure here is logged, never raised — a broken
healing check must not mark the analysis failed.
"""

from typing import Optional

from sqlalchemy.orm import Session

from app.healing.executor import execute_remediation
from app.healing.gates import evaluate_gates, persist_gate_result
from app.healing.models import Remediation
from app.healing.tasks import schedule_recovery_check
from app.incident_analysis.models import Incident
from app.services.repository import ServiceRepository
from app.shared.events import HEALING_ACTION, publish_event
from app.shared.logging import logger
from app.shared.metrics import record_healing


def evaluate_and_execute(
    db: Session,
    *,
    incident: Incident,
    service_name: Optional[str] = None,
) -> Optional[Remediation]:
    """Run the three gates for a diagnosed incident. None if no action.

    P8-4: everything this function writes happens inside a SAVEPOINT. A
    healing failure rolls back only that savepoint, so a diagnosis that is
    already stored cannot be discarded by a healing bug, and the caller's
    transaction is left usable.
    """
    action_type: Optional[str] = incident.remediation_action  # type: ignore[assignment]
    if not action_type:
        return None

    savepoint = db.begin_nested()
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
                # P8-1: a restart that did not raise is NOT a recovery.
                # `success` stays NULL until the recovery check verifies the
                # service's own metrics, so Gate 3 never counts an attempt
                # that proves nothing.
                db.flush()
                schedule_recovery_check(str(row.id))

        # Phase 9: one increment per gate evaluation. `executed` reflects
        # the row, so an operator-only action is not counted as executed.
        # `success=none` means the outcome is still open.
        actual_executed = bool(row.executed)
        record_healing(action_type, actual_executed, None)

        publish_event(
            HEALING_ACTION,
            {
                "incident_id": str(incident.id),
                "action_type": action_type,
                "gate1": result.gate1_passed,
                "gate2": result.gate2_passed,
                "gate3": result.gate3_passed,
                "executed": actual_executed,
            },
        )
        logger.info(
            "healing.evaluated",
            incident_id=str(incident.id),
            action=action_type,
            gate1=result.gate1_passed,
            gate2=result.gate2_passed,
            gate3=result.gate3_passed,
            executed=actual_executed,
        )
        savepoint.commit()
        return row
    except Exception as exc:  # noqa: BLE001 — healing must never fail analysis
        logger.error(
            "healing.evaluation_failed",
            incident_id=str(incident.id),
            error=str(exc),
        )
        # Roll back only the healing savepoint, and only if it is still open.
        try:
            if savepoint.is_active:
                savepoint.rollback()
        except Exception:  # noqa: BLE001 — never mask the original failure
            logger.error("healing.savepoint_rollback_failed")
        return None
