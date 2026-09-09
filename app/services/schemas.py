"""Pydantic schemas for service routes (Blueprint v2 Section 2.4).

Metric-related schemas (MetricSnapshotCreate, MetricSnapshotResponse,
MetricListResponse, MetricIngestionResponse) moved to
app.ingestion.schemas in the Phase 3 cycle fix.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ServiceCreate(BaseModel):
    """Request body for POST /services."""

    name: str
    environment: str = "production"


class ServiceResponse(BaseModel):
    """A single service record."""

    model_config = {"from_attributes": True}

    id: UUID
    name: str
    environment: str
    baseline_cpu: float
    baseline_memory: float
    baseline_error_rate: float
    created_at: datetime
    updated_at: datetime


class ServiceListResponse(BaseModel):
    """Response payload for GET /services."""

    services: list[ServiceResponse]
