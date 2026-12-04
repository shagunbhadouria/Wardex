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

from pydantic import BaseModel, field_validator


class MetricSnapshotCreate(BaseModel):
    """Request body for POST /services/:id/metrics.

    Real bug found and fixed during Phase 6 error review, confirmed
    live before this validator existed: standard JSON forbids
    Infinity/NaN literals, but Python's own json module (used by many
    HTTP clients, including Python's requests/httpx under some
    configurations) will happily emit and parse them, and bare `float`
    fields accept them with zero complaint from Pydantic by default.
    An `Infinity` sent as cpu_percent passed this schema, was persisted
    to Postgres successfully (floats accept it), and then crashed the
    real Celery scoring task with an unhandled
    `ValueError: Input X contains infinity` from scikit-learn — after
    exhausting 3 retries, since the same bad value would fail identically
    every time (R-31: validation belongs at the boundary, not
    discovered three retries deep in a background worker).
    """

    cpu_percent: float
    memory_percent: float
    error_rate: float
    api_latency_ms: float
    request_count: int = 0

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
