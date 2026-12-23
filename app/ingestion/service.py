"""Service layer for the ingestion feature (Blueprint v2 3.2)."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.ingestion.models import MetricSnapshot
from app.ingestion.repository import MetricSnapshotRepository
from app.ingestion.tasks import run_anomaly_detection
from app.services.service import ServiceService
from app.shared.celery_retry import dispatch_task
from app.shared.logging import logger
from app.shared.metrics import record_metric_ingested


class MetricSnapshotService:
    """Business logic for reading and writing metric snapshots."""

    def __init__(self, db: Session) -> None:
        self.repo = MetricSnapshotRepository(db)
        self.service_service = ServiceService(db)

    def list_for_service(self, service_id: UUID) -> list[MetricSnapshot]:
        # Raises NotFoundError if the service doesn't exist — a real
        # edge case (R-78 "edge cases handled") the Phase 2 stub never
        # checked, since it always returned an empty list regardless.
        self.service_service.get_service_or_404(service_id)
        return self.repo.list_for_service(service_id)

    def list_recent(
        self,
        service_id: UUID,
        *,
        limit: int,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> list[MetricSnapshot]:
        """Bounded, newest-first metric list for GET /services/:id/metrics.

        BUG-011: the route used to call list_for_service with no limit
        control. 404s first if the service doesn't exist (R-78 edge case).
        """
        self.service_service.get_service_or_404(service_id)
        return self.repo.list_recent_for_service(
            service_id, limit=limit, start=start, end=end
        )

    def ingest(
        self,
        *,
        service_id: UUID,
        cpu_percent: float,
        memory_percent: float,
        error_rate: float,
        api_latency_ms: float,
        request_count: int,
    ) -> MetricSnapshot:
        self.service_service.get_service_or_404(service_id)

        snapshot = self.repo.create(
            service_id=service_id,
            cpu_percent=cpu_percent,
            memory_percent=memory_percent,
            error_rate=error_rate,
            api_latency_ms=api_latency_ms,
            request_count=request_count,
        )
        try:
            svc = self.service_service.get_service_or_404(service_id)
            record_metric_ingested(str(svc.name))
        except Exception as exc:  # noqa: BLE001 - metrics never break ingestion
            logger.warn("metrics.ingested_skipped", error=str(exc))
        logger.info(
            "metric_snapshot.ingested",
            service_id=str(service_id),
            snapshot_id=snapshot.id,
            cpu_percent=cpu_percent,
        )
        # Phase 5: dispatch async scoring off the request path (Blueprint
        # v2 2.1 "FastAPI route validates and acknowledges (<50ms) ...
        # event enqueued to Celery"). The snapshot itself is already
        # committed above, so the task re-reads it by ID rather than
        # receiving the ORM object (Celery messages are JSON, not live
        # sessions). anomaly_detected on the HTTP response below stays
        # False regardless — scoring happens after the response is
        # already sent, per the async architecture, not before it.
        #
        # Scoring uses the trained Isolation Forest (Phase 6); if no model
        # artifact is present the task logs it and stores no score.
        dispatch_task(
            run_anomaly_detection,
            snapshot.id,
            event="anomaly_detection.dispatch_failed",
            snapshot_id=snapshot.id,
        )
        return snapshot
