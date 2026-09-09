"""SQLAlchemy model for the `metric_snapshots` table (Blueprint v2 2.3).

Time-series metric data, queried by anomaly detection (Phase 6). FKs
into services — must be created after the services table (R-70).
"""

from sqlalchemy import BigInteger, Boolean, Column, Float, ForeignKey, Index, Integer
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID
from sqlalchemy.sql import func

from app.database import Base


class MetricSnapshot(Base):
    """A single metric reading for a service at a point in time.

    id is BIGSERIAL, not UUID, deliberately — Blueprint 2.3: "Sequential
    — faster inserts than UUID at this write volume." This is the
    highest-write-volume table in the schema (one row per service per
    scrape interval), unlike services which is few-rows/mostly-read.
    """

    __tablename__ = "metric_snapshots"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    service_id = Column(
        UUID(as_uuid=True), ForeignKey("services.id"), nullable=False
    )
    cpu_percent = Column(Float, nullable=False)
    memory_percent = Column(Float, nullable=False)
    error_rate = Column(Float, nullable=False)
    api_latency_ms = Column(Float, nullable=False)
    request_count = Column(Integer, nullable=False, server_default="0")
    anomaly_score = Column(Float, nullable=True, default=None)
    is_anomalous = Column(Boolean, nullable=False, server_default="false")
    recorded_at = Column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        # Primary query pattern for anomaly detection (Blueprint 2.3):
        # "give me the last N readings for service X, newest first."
        # Verified via a standalone compile check that .desc() on a
        # class-body column reference produces real "... DESC" DDL, not
        # a no-op — confirmed before shipping, not assumed.
        Index(
            "ix_metric_snapshots_service_id_recorded_at",
            service_id,
            recorded_at.desc(),
        ),
        # Dashboard's "recent anomalies" query (Blueprint 2.3).
        Index(
            "ix_metric_snapshots_is_anomalous_recorded_at",
            is_anomalous,
            recorded_at,
        ),
    )
