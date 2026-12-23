"""Repository for the `metric_snapshots` table (Blueprint v2 3.2)."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.ingestion.models import MetricSnapshot


class MetricSnapshotRepository:
    """Repository for MetricSnapshot."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, snapshot_id: int) -> Optional[MetricSnapshot]:
        """Fetches a single snapshot by its BIGSERIAL id.

        Added in Phase 5 — the Celery scoring task (app.ingestion.tasks)
        re-reads the row by ID rather than receiving the ORM object
        directly, since a live SQLAlchemy session can't cross a Celery
        message boundary (task_serializer="json").
        """
        return (
            self.db.query(MetricSnapshot)
            .filter(MetricSnapshot.id == snapshot_id)
            .first()
        )

    def update_anomaly_result(
        self,
        snapshot_id: int,
        *,
        anomaly_score: Optional[float],
        is_anomalous: bool,
    ) -> Optional[MetricSnapshot]:
        """Persists the scoring result computed by the Phase 5 Celery task.

        Returns None (no-op) if the row no longer exists rather than
        raising — the task itself already checks existence via
        get_by_id before calling this, so a None here would only occur
        under a genuine race (row deleted between the two calls), which
        is not worth failing the task over.
        """
        snapshot = self.get_by_id(snapshot_id)
        if snapshot is None:
            return None
        snapshot.anomaly_score = anomaly_score  # type: ignore[assignment]  # TYPE-002
        snapshot.is_anomalous = is_anomalous  # type: ignore[assignment]  # TYPE-002
        self.db.commit()
        self.db.refresh(snapshot)
        return snapshot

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

    def list_between(
        self,
        service_id: UUID,
        start: datetime,
        end: datetime,
        *,
        limit: Optional[int] = None,
        exclude_anomalous: bool = False,
    ) -> list[MetricSnapshot]:
        """Snapshots for one service recorded in [start, end], oldest first.

        Phase 7 evidence builder (app.incident_analysis.evidence): the
        baseline window excludes rows already flagged anomalous so a spike
        cannot inflate its own baseline, and the recent window includes
        them because that's the behaviour under analysis. Ordering is
        ascending so the LLM prompt reads chronologically; the caller
        decides which end matters.
        """
        query = self.db.query(MetricSnapshot).filter(
            MetricSnapshot.service_id == service_id,
            MetricSnapshot.recorded_at >= start,
            MetricSnapshot.recorded_at <= end,
        )
        if exclude_anomalous:
            query = query.filter(MetricSnapshot.is_anomalous.is_(False))
        query = query.order_by(MetricSnapshot.recorded_at.asc())
        if limit is not None:
            query = query.limit(limit)
        return query.all()

    def list_recent_for_service(
        self,
        service_id: UUID,
        *,
        limit: int,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> list[MetricSnapshot]:
        """Newest-first snapshots for GET /services/:id/metrics (BUG-011).

        Separate from list_between, which the incident pipeline depends on
        (ascending order, optional anomaly exclusion). Always bounded by
        `limit`; start/end are optional inclusive time bounds.
        """
        query = self.db.query(MetricSnapshot).filter(
            MetricSnapshot.service_id == service_id
        )
        if start is not None:
            query = query.filter(MetricSnapshot.recorded_at >= start)
        if end is not None:
            query = query.filter(MetricSnapshot.recorded_at <= end)
        return query.order_by(MetricSnapshot.recorded_at.desc()).limit(limit).all()

    def count_anomalous_since(self, service_id: UUID, since: datetime) -> int:
        """Counts anomalous snapshots for a service since a timestamp.

        This is the whole incident-confirmation rule's evidence (5.2):
        "confirmed" means at least settings.INCIDENT_CONFIRMATION_COUNT
        anomalous snapshots for the same service inside the window. Uses
        the existing (is_anomalous, recorded_at) index from Blueprint 2.3.
        """
        count = (
            self.db.query(func.count(MetricSnapshot.id))
            .filter(
                MetricSnapshot.service_id == service_id,
                MetricSnapshot.is_anomalous.is_(True),
                MetricSnapshot.recorded_at >= since,
            )
            .scalar()
        )
        return int(count or 0)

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
