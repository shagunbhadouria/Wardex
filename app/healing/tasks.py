"""Recovery verification for an executed remediation (Phase 8, P8-1).

Blueprint v2 §2.3 defines `remediations.success` as "service recovered within
15 minutes". A restart call that did not raise proves the API call worked,
not that the service recovered, so `service.py` leaves `success` NULL and
schedules this task instead. Gate 3 counts only verified successes, which is
what makes the history it counts mean something.
"""

from datetime import datetime, timezone
from uuid import UUID

# Same rule as the other task modules: the worker only imports what
# app.celery_app's `include=[...]` lists, so every table touched is imported.
import app.incident_analysis.models  # noqa: F401,E402
import app.ingestion.models  # noqa: F401,E402
import app.services.models  # noqa: F401,E402
from app.celery_app import celery
from app.config import settings
from app.database import SessionLocal
from app.healing.repository import RemediationRepository
from app.incident_analysis.repository import IncidentRepository
from app.ingestion.repository import MetricSnapshotRepository
from app.shared.celery_retry import retry_or_fail
from app.shared.logging import logger
from app.shared.metrics import record_healing

RECOVERY_TASK_NAME = "healing.check_recovery"


def schedule_recovery_check(remediation_id: str) -> None:
    """Schedules the verification ~15 minutes out.

    A broker failure here must not fail the healing path: the row simply
    stays undecided, which is honest (Gate 3 ignores it) and is logged.
    """
    try:
        celery.send_task(
            RECOVERY_TASK_NAME,
            args=[remediation_id],
            countdown=settings.HEALING_RECOVERY_CHECK_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 — logged, never raised
        logger.error(
            "healing.recovery_schedule_failed",
            remediation_id=remediation_id,
            error=str(exc),
        )


def decided_outcome(anomalous_flags: list[bool]) -> bool:
    """True when the latest reading after the action is not anomalous.

    No readings at all is NOT a recovery: nothing was observed, so the
    result is False rather than an optimistic default.
    """
    if not anomalous_flags:
        return False
    return not anomalous_flags[-1]


def _check(db, task, remediation_id: str) -> dict:
    repo = RemediationRepository(db)
    row = repo.get_by_id(UUID(remediation_id))
    if row is None:
        logger.warn("healing.recovery_remediation_not_found",
                    remediation_id=remediation_id)
        return {"remediation_id": remediation_id, "status": "not_found"}
    if row.success is not None:
        return {"remediation_id": remediation_id, "status": "already_decided"}
    if not row.executed:
        return {"remediation_id": remediation_id, "status": "not_executed"}

    incident = IncidentRepository(db).get_by_id(UUID(str(row.incident_id)))
    if incident is None:
        return {"remediation_id": remediation_id, "status": "incident_missing"}

    executed_at = row.executed_at
    if executed_at.tzinfo is None:
        executed_at = executed_at.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    snapshots = MetricSnapshotRepository(db).list_between(
        incident.service_id, executed_at, now
    )
    recovered = decided_outcome([bool(s.is_anomalous) for s in snapshots])
    elapsed = max(0, int((now - executed_at).total_seconds()))
    repo.record_outcome(
        row, success=recovered, recovery_time_seconds=elapsed
    )
    db.commit()
    # Phase 9: the verified verdict, separate series from the attempt.
    record_healing(str(row.action_type), True, recovered)
    logger.info(
        "healing.recovery_checked",
        remediation_id=remediation_id,
        success=recovered,
        recovery_seconds=elapsed,
        observed_snapshots=len(snapshots),
    )
    return {
        "remediation_id": remediation_id,
        "success": recovered,
        "recovery_seconds": elapsed,
    }


@celery.task(
    bind=True,
    name=RECOVERY_TASK_NAME,
    max_retries=settings.CELERY_MAX_RETRIES,
    default_retry_delay=settings.CELERY_RETRY_BASE_DELAY_SECONDS,
    acks_late=True,
)
def check_recovery(self, remediation_id: str) -> dict:
    """Verifies one executed remediation and records the honest outcome."""
    db = SessionLocal()
    try:
        return _check(db, self, remediation_id)
    except Exception as exc:  # noqa: BLE001 — retried, then logged as failed
        db.rollback()
        return retry_or_fail(
            self,
            exc,
            "healing.recovery_check_failed",
            remediation_id=remediation_id,
        )
    finally:
        db.close()
