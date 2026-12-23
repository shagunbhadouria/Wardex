"""Pydantic schemas for metric ingestion routes (Blueprint v2 Section 2.4).

Moved here from app.services.schemas (Phase 3 cycle fix): these are
ingestion's own request/response contracts, not the Service resource's.
Keeping them in app.services meant app.ingestion.routes would need to
import back from app.services just to expose its own endpoint shapes —
a needless second edge on top of the real one (ingestion needs
ServiceService for the 404 check). Splitting them here means the
dependency between the two modules is one-directional:
app.ingestion -> app.services, never the reverse (Rule R-48).
"""

from datetime import datetime
from math import isfinite
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

PERCENT_MIN = 0.0
PERCENT_MAX = 100.0
ERROR_RATE_MAX = 1_000_000.0
API_LATENCY_MS_MAX = 600_000.0  # 10 minutes; anything above is a bad reading
POSTGRES_INT_MAX = 2_147_483_647  # metric_snapshots.request_count is INTEGER


class MetricSnapshotCreate(BaseModel):
    """Request body for POST /services/:id/metrics.

    Bug history (both confirmed live, both boundary-validation gaps, R-31):
    - Phase 6: Infinity/NaN passed bare `float` fields, were persisted, then
      crashed the Celery scoring task after 3 retries. Fixed by the
      _reject_non_finite validator below.
    - Phase 12 QA: finite-but-invalid values were accepted (cpu_percent=150
      or -5, request_count=-1, api_latency_ms=1e308), which would corrupt
      Isolation Forest inputs and service baselines. Fixed with the range
      constraints below. Ranges follow Blueprint 2.3 (cpu/memory 0-100).
    """

    cpu_percent: float = Field(ge=PERCENT_MIN, le=PERCENT_MAX)
    memory_percent: float = Field(ge=PERCENT_MIN, le=PERCENT_MAX)
    error_rate: float = Field(ge=0, le=ERROR_RATE_MAX)
    api_latency_ms: float = Field(ge=0, le=API_LATENCY_MS_MAX)
    request_count: int = Field(default=0, ge=0, le=POSTGRES_INT_MAX)

    @field_validator("cpu_percent", "memory_percent", "error_rate", "api_latency_ms")
    @classmethod
    def _reject_non_finite(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError(
                "must be a finite number (Infinity and NaN are not accepted)"
            )
        return value


class MetricSnapshotResponse(BaseModel):
    """A single metric snapshot record."""

    model_config = {"from_attributes": True}

    id: int
    service_id: UUID
    cpu_percent: float
    memory_percent: float
    error_rate: float
    api_latency_ms: float
    request_count: int
    anomaly_score: Optional[float] = None
    is_anomalous: bool = False
    recorded_at: datetime


class MetricListResponse(BaseModel):
    """Response payload for GET /services/:id/metrics."""

    metrics: list[MetricSnapshotResponse]


class MetricIngestionResponse(BaseModel):
    """Response payload for POST /services/:id/metrics."""

    snapshot_id: Optional[int] = None
    service_id: UUID
    anomaly_detected: bool = False
    status: str = "received"
