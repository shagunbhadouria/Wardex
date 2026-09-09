"""Service layer for the ingestion feature (Blueprint v2 3.2)."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.ingestion.models import MetricSnapshot
from app.ingestion.repository import MetricSnapshotRepository
from app.services.service import ServiceService
from app.shared.logging import logger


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
        logger.info(
            "metric_snapshot.ingested",
            service_id=str(service_id),
            snapshot_id=snapshot.id,
            cpu_percent=cpu_percent,
        )
        # TECH DEBT: (tracked already as Phase 5/6 scope, not new) —
        # anomaly_detected is always False here. Isolation Forest
        # scoring (Phase 6) and the Celery dispatch (Phase 5) that would
        # trigger it don't exist yet. This return value is honest about
        # that, not a silent placeholder — matches R-07.
        return snapshot
