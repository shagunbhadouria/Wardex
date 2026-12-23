"""Incident confirmation rule — decides whether an anomaly opens an incident.

This is the 5.2 trigger, deliberately a service function (not inline SQL in
the Celery task) so the rule is testable on its own and the ingestion task
stays a transport concern.

The rule is the author's decision, not something the Blueprint specifies, so
it is logged in CHANGELOG.md's Phase 7 Decision Register:

  "Confirmed" = at least INCIDENT_CONFIRMATION_COUNT anomalous snapshots for
  the same service inside INCIDENT_CONFIRMATION_WINDOW_SECONDS, with no
  open/analyzing incident already in flight for that service.

Why a count-over-window rather than a single spike: one Isolation Forest
point anomaly is noisy, and a portfolio demo that opens an incident on every
lone blip makes the analysis pipeline look unreliable. Two within two
minutes is the smallest rule that still fires on the injected chaos spike.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.incident_analysis.evidence import as_utc
from app.incident_analysis.evidence_builder import (
    build_evidence,
    classify_anomaly,
    classify_severity,
)
from app.incident_analysis.repository import IncidentRepository
from app.incident_analysis.tasks import run_incident_analysis
from app.ingestion.models import MetricSnapshot
from app.ingestion.repository import MetricSnapshotRepository
from app.services.repository import ServiceRepository
from app.shared.celery_retry import dispatch_task
from app.shared.logging import logger
from app.shared.metrics import record_incident


def _confirmation_window_start(now: datetime) -> datetime:
    return now - timedelta(seconds=settings.INCIDENT_CONFIRMATION_WINDOW_SECONDS)


def _check_existing_incident(
    repository: IncidentRepository, service_id: Any
) -> Optional[Any]:
    """Return existing incident if one is active for this service, else None."""
    existing = repository.get_active_for_service(service_id)
    if existing is not None:
        logger.info(
            "incident_confirmation.deduped",
            service_id=str(service_id),
            incident_id=str(existing.id),
            existing_status=existing.status,
        )
        return existing
    return None


def _build_evidence_bundle(
    db: Session,
    service_id: Any,
    service_name: str,
    detected_at: Any,
) -> Any:
    """Build the evidence bundle for incident creation."""
    return build_evidence(
        db,
        service_id=service_id,
        service_name=service_name,
        detected_at=detected_at,  # type: ignore[arg-type]
        incident_id=None,
    )


def _classify_incident(
    bundle: Any,
    threshold_pct: float,
) -> tuple[Any, Any]:
    """Classify anomaly type and severity from the evidence bundle."""
    latest = bundle.latest_snapshot()
    anomaly_type, top_metric = classify_anomaly(latest, threshold_pct)
    severity = classify_severity(latest, bundle.max_deviation()[1])
    return anomaly_type, severity


def _create_fingerprint(
    snapshot: MetricSnapshot,
    bundle: Any,
    anomaly_type: Any,
    top_metric: Any,
) -> dict[str, Any]:
    """Create the incident fingerprint dict."""
    return {
        "service_id": str(snapshot.service_id),
        "anomaly_type": anomaly_type,
        "time_bucket": bundle.time_bucket,
        "top_metric": top_metric,
    }


def _create_and_dispatch_incident(
    db: Session,
    repository: IncidentRepository,
    snapshot: MetricSnapshot,
    service_name: str,
    detected_at: Any,
    anomaly_type: Any,
    severity: Any,
    fingerprint: dict[str, Any],
) -> str:
    """Create the incident and dispatch analysis task."""
    incident = repository.create(
        service_id=snapshot.service_id,  # type: ignore[arg-type]
        severity=severity,
        anomaly_type=anomaly_type,
        fingerprint=fingerprint,
        detected_at=detected_at,  # type: ignore[arg-type]
    )
    try:
        record_incident("open", str(severity))
    except Exception:  # noqa: BLE001 - metrics never block incident creation
        pass
    logger.info(
        "incident.created",
        incident_id=str(incident.id),
        service_id=str(snapshot.service_id),
        severity=severity,
        anomaly_type=anomaly_type,
    )
    dispatch_task(
        run_incident_analysis,
        str(incident.id),
        event="incident_analysis.dispatch_failed",
        incident_id=str(incident.id),
    )
    return str(incident.id)


def is_confirmed(db: Session, snapshot: MetricSnapshot) -> bool:
    """True when this service has enough recent anomalies to open an incident.

    The snapshot's own anomalous flag is already persisted by the caller, so
    it counts toward the total — that is intentional: the current reading is
    part of the evidence, not an extra.
    """
    count = MetricSnapshotRepository(db).count_anomalous_since(
        snapshot.service_id,  # type: ignore[arg-type]
        _confirmation_window_start(datetime.now(timezone.utc)),
    )
    logger.info(
        "incident_confirmation.evaluated",
        service_id=str(snapshot.service_id),
        snapshot_id=snapshot.id,
        anomalous_in_window=count,
        required=settings.INCIDENT_CONFIRMATION_COUNT,
        window_seconds=settings.INCIDENT_CONFIRMATION_WINDOW_SECONDS,
    )
    return count >= settings.INCIDENT_CONFIRMATION_COUNT


def maybe_open_incident(db: Session, snapshot: MetricSnapshot) -> Optional[str]:
    """Opens an incident (and dispatches analysis) if the rule fires.

    Returns the new incident id as a string, or None when nothing was
    opened. Dispatch failure is non-fatal (app.shared.celery_retry.
    dispatch_task logs it): the incident row is already committed and a
    human can still see it, which is better than losing the incident
    because the broker was briefly down.
    """
    # Serialize check-then-insert per service (BUG-021). Released when
    # repository.create commits, so a concurrent worker re-checks and dedupes.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:sid))"),
        {"sid": str(snapshot.service_id)},
    )
    repository = IncidentRepository(db)
    existing = _check_existing_incident(repository, snapshot.service_id)
    if existing is not None:
        return None
    if not is_confirmed(db, snapshot):
        return None

    service_repo = ServiceRepository(db)
    service = service_repo.get_by_id(snapshot.service_id)  # type: ignore[arg-type]
    service_name = (
        str(service.name) if service is not None else str(snapshot.service_id)
    )  # type: ignore[union-attr]
    detected_at = as_utc(snapshot.recorded_at)  # type: ignore[arg-type]  # TYPE-002

    bundle = _build_evidence_bundle(
        db,
        service_id=snapshot.service_id,  # type: ignore[arg-type]
        service_name=service_name,  # type: ignore[arg-type]
        detected_at=detected_at,  # type: ignore[arg-type]
    )

    threshold_pct = settings.CORRELATION_GUARD_MIN_DEVIATION_PCT
    anomaly_type, severity = _classify_incident(bundle, threshold_pct)

    fingerprint = _create_fingerprint(snapshot, bundle, anomaly_type, top_metric=None)

    # We need top_metric from classify_anomaly, let's recalculate
    latest = bundle.latest_snapshot()
    anomaly_type, top_metric = classify_anomaly(latest, threshold_pct)
    fingerprint = _create_fingerprint(snapshot, bundle, anomaly_type, top_metric)

    return _create_and_dispatch_incident(
        db,
        repository,
        snapshot,
        service_name,  # type: ignore[arg-type]
        detected_at,
        anomaly_type,
        severity,
        fingerprint,
    )
