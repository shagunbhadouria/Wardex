"""Repository for the `metric_snapshots` table (Blueprint v2 3.2)."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.ingestion.models import MetricSnapshot


class MetricSnapshotRepository:
    """Repository for MetricSnapshot."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_service(
        self, service_id: UUID, limit: int = 100
    ) -> list[MetricSnapshot]:
        return (
            self.db.query(MetricSnapshot)
            .filter(MetricSnapshot.service_id == service_id)
            .order_by(MetricSnapshot.recorded_at.desc())
            .limit(limit)
            .all()
        )

    def create(
        self,
        *,
        service_id: UUID,
        cpu_percent: float,
        memory_percent: float,
        error_rate: float,
        api_latency_ms: float,
        request_count: int = 0,
    ) -> MetricSnapshot:
        snapshot = MetricSnapshot(
            service_id=service_id,
            cpu_percent=cpu_percent,
            memory_percent=memory_percent,
            error_rate=error_rate,
            api_latency_ms=api_latency_ms,
            request_count=request_count,
        )
        self.db.add(snapshot)
        self.db.commit()
        self.db.refresh(snapshot)
        return snapshot
