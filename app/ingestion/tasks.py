"""Celery tasks for the ingestion feature (Blueprint v2 Phase 5-7).

Phase 5 built the pipeline mechanics (async dispatch, retry/backoff).
Phase 6 replaces the honest stub scorer with real Isolation Forest
inference (app.anomaly_detection.model) — trained offline via
scripts/train_isolation_forest.py against synthetic data (see that
module's docstring on why synthetic, and app.config.settings for the
ANOMALY_THRESHOLD used at inference time).

Retry strategy (R-88, R-38): max retries and base delay come from
settings (CELERY_MAX_RETRIES, CELERY_RETRY_BASE_DELAY_SECONDS) with
exponential backoff via app.shared.celery_retry. acks_late=True so a
worker crash mid-task requeues the message (standard Celery ack
semantics per Blueprint v2 Section 2.6) instead of silently losing the
snapshot's scoring pass. There is no dead-letter queue table yet: once
retries are exhausted the task logs the terminal failure structurally
(R-42) and returns without raising, so Celery does not retry forever.
A dedicated DLQ (dead-letter table + alerting) is real, deferred scope:

TECH DEBT: OBS-002 — no dead-letter table for scoring tasks that
exhaust retries. Currently a terminal failure is a structured log line
only. Add a `failed_tasks` table + alert (R-88's "alert on DLQ depth")
if/when this becomes an observed problem, not speculatively now.

Phase 7 adds the incident trigger: when Isolation Forest marks a snapshot
anomalous, this task emits the `anomaly_detected` WebSocket event and asks
app.incident_analysis.detection whether that anomaly confirms an incident
(5.2). Both are non-fatal — see _handle_confirmed_anomaly.
"""

from typing import Optional

from celery import Task
from sqlalchemy.orm import Session

# Registers `services` on Base.metadata before this task ever runs a
# query. In the FastAPI process, app.main transitively imports every
# route module, so app.services.models is always loaded by the time a
# request comes in. The Celery worker process is different: it only
# imports what app.celery_app's `include=[...]` lists (this module),
# so without this import, MetricSnapshot's `ForeignKey("services.id")`
# has no `services` table in this process's metadata to resolve
# against — confirmed live: a real worker hit NoReferencedTableError on
# the first dispatched task before this line was added, not a
# hypothetical concern.
import app.services.models  # noqa: F401,E402
from app.anomaly_detection.model import get_detector
from app.celery_app import celery
from app.config import settings
from app.database import SessionLocal
from app.incident_analysis.detection import maybe_open_incident
from app.ingestion.models import MetricSnapshot
from app.ingestion.repository import MetricSnapshotRepository
from app.services.repository import ServiceRepository
from app.shared.celery_retry import retry_or_fail
from app.shared.events import ANOMALY_DETECTED, publish_event
from app.shared.logging import logger
from app.shared.metrics import record_anomaly


def _score(
    cpu_percent: float, memory_percent: float, error_rate: float, api_latency_ms: float
) -> tuple[float | None, bool]:
    """Scores one metric point using the trained Isolation Forest.

    Returns (anomaly_score, is_anomalous). Falls back to (None, False)
    — the same honest "no result" shape Phase 5's stub used — if no
    trained model artifact exists yet (e.g. a fresh checkout before
    scripts/train_isolation_forest.py has ever been run). This is
    deliberately NOT a fake heuristic dressed up as ML; it's the
    documented behavior of get_detector() returning None, surfaced
    honestly rather than crashing the task or silently guessing.
    """
    detector = get_detector()
    if detector is None:
        logger.warn("anomaly_detection.no_model_loaded")
        return None, False
    return detector.score(cpu_percent, memory_percent, error_rate, api_latency_ms)


def _handle_confirmed_anomaly(
    db: Session, snapshot: MetricSnapshot, score: Optional[float]
) -> None:
    """Emits `anomaly_detected` and applies the incident confirmation rule.

    Phase 7 (5.2/5.7). Both halves are non-fatal by design: a Redis publish
    failure or a broker dispatch failure must not fail the scoring task,
    because the snapshot's score is already persisted and re-running the
    task would not produce a different verdict.
    """
    service = ServiceRepository(db).get_by_id(
        snapshot.service_id  # type: ignore[arg-type]
    )
    # Phase 9: one increment per confirmed anomalous snapshot.
    record_anomaly(str(service.name) if service is not None else "unknown")
    publish_event(
        ANOMALY_DETECTED,
        {
            "service_id": str(snapshot.service_id),
            "service_name": service.name if service is not None else None,
            "anomaly_score": score,
            "metric_snapshot": {
                "id": snapshot.id,
                "cpu_percent": snapshot.cpu_percent,
                "memory_percent": snapshot.memory_percent,
                "error_rate": snapshot.error_rate,
                "api_latency_ms": snapshot.api_latency_ms,
                "recorded_at": snapshot.recorded_at,
            },
        },
    )
    maybe_open_incident(db, snapshot)


@celery.task(
    bind=True,
    name="ingestion.run_anomaly_detection",
    max_retries=settings.CELERY_MAX_RETRIES,
    default_retry_delay=settings.CELERY_RETRY_BASE_DELAY_SECONDS,
    acks_late=True,
)
def run_anomaly_detection(self: Task, snapshot_id: int) -> dict:
    """Scores a metric snapshot for anomalies and persists the result.

    Re-reads the row by ID: Celery messages are JSON, so a live ORM
    object can't cross the process boundary.
    """
    db: Session = SessionLocal()
    try:
        repo = MetricSnapshotRepository(db)
        snapshot = repo.get_by_id(snapshot_id)
        if snapshot is None:
            # Not retryable: the row is gone. Log and stop (R-41).
            logger.warn(
                "anomaly_detection.snapshot_not_found",
                snapshot_id=snapshot_id,
            )
            return {"snapshot_id": snapshot_id, "status": "not_found"}

        anomaly_score, is_anomalous = _score(
            snapshot.cpu_percent,  # type: ignore[arg-type]  # TYPE-002
            snapshot.memory_percent,  # type: ignore[arg-type]  # TYPE-002
            snapshot.error_rate,  # type: ignore[arg-type]  # TYPE-002
            snapshot.api_latency_ms,  # type: ignore[arg-type]  # TYPE-002
        )
        repo.update_anomaly_result(
            snapshot_id, anomaly_score=anomaly_score, is_anomalous=is_anomalous
        )

        logger.info(
            "anomaly_detection.scored",
            snapshot_id=snapshot_id,
            service_id=str(snapshot.service_id),
            anomaly_score=anomaly_score,
            is_anomalous=is_anomalous,
        )
        if is_anomalous:
            _handle_confirmed_anomaly(db, snapshot, anomaly_score)
        return {
            "snapshot_id": snapshot_id,
            "status": "scored",
            "is_anomalous": is_anomalous,
        }
    except Exception as exc:  # noqa: BLE001 — any DB/connection failure retries
        db.rollback()
        return retry_or_fail(
            self,
            exc,
            "anomaly_detection.failed_permanently",
            snapshot_id=snapshot_id,
        )
    finally:
        db.close()
