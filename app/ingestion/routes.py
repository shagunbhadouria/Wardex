"""Metric ingestion routes (Blueprint v2 Section 2.4).

Moved here from app.services.routes (Phase 3 cycle fix — see
app.ingestion.schemas docstring for the full reasoning). Still mounted
under the /services prefix in app.main, matching the locked API
contract's paths (GET/POST /services/:id/metrics) — only the module
that owns the handlers changed, not the URLs.

TECH DEBT FIX (Phase 3/4 final audit): auth was never actually wired
onto these two routes despite require_api_key/get_current_user already
existing, tested, and correct in isolation since Phase 4 — a real gap
found by testing the live endpoint with zero auth headers rather than
trusting that "the dependency exists and is tested" meant "the
dependency is attached." Confirmed live before this fix: POST returned
201 with no credentials at all. Closed here per the locked contract:
GET is JWT (100/min), POST is API Key (1000/min) — Blueprint v2 Section
2.4's contract table and 2.5's "service_agent | POST
/services/:id/metrics only" RBAC row.
"""

from uuid import UUID

from datetime import datetime
from typing import Optional

from fastapi import Query, APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, require_api_key
from app.database import get_db
from app.ingestion.schemas import (
    MetricIngestionResponse,
    MetricListResponse,
    MetricSnapshotCreate,
    MetricSnapshotResponse,
)
from app.ingestion.service import MetricSnapshotService
from app.shared.rate_limit import limiter
from app.shared.types import ApiResponse

router = APIRouter(prefix="/services", tags=["Services"])


@router.get(
    "/{service_id}/metrics",
    response_model=ApiResponse[MetricListResponse],
    summary="Get recent metric snapshots for a service",
)
@limiter.limit("100/minute")
async def get_service_metrics(
    request: Request,
    service_id: UUID,
    limit: int = Query(default=100, ge=1, le=1000),
    from_: Optional[datetime] = Query(default=None, alias="from"),
    to: Optional[datetime] = None,
    db: Session = Depends(get_db),
    _current_user=Depends(get_current_user),
) -> ApiResponse[MetricListResponse]:
    snapshots = MetricSnapshotService(db).list_recent(
        service_id, limit=limit, start=from_, end=to
    )
    return ApiResponse[MetricListResponse](
        success=True,
        data=MetricListResponse(
            metrics=[MetricSnapshotResponse.model_validate(s) for s in snapshots]
        ),
    )


@router.post(
    "/{service_id}/metrics",
    response_model=ApiResponse[MetricIngestionResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a metric snapshot for a service",
)
@limiter.limit("1000/minute")
async def ingest_service_metrics(
    request: Request,
    service_id: UUID,
    payload: MetricSnapshotCreate,
    db: Session = Depends(get_db),
    _api_key: str = Depends(require_api_key),
) -> ApiResponse[MetricIngestionResponse]:
    """Persists the snapshot for real (Phase 3), dispatches real
    Isolation Forest scoring asynchronously (Phase 5 pipeline + Phase 6
    model — see app.ingestion.tasks). anomaly_detected stays False in
    THIS response regardless of the eventual real result: scoring runs
    on a Celery worker after this response is already sent (that's the
    point of async dispatch — the request path doesn't block on it), so
    there is genuinely no result yet at response time. This is not the
    same honest-False as before Phase 6 existed (there, no model
    existed at all); it's now an honest reflection of response timing,
    not of missing functionality. A caller wanting the real result
    reads it back via GET /services/:id/metrics after scoring
    completes, or (once built — not yet, a later phase) via the
    `anomaly_detected` WebSocket event.
    """
    snapshot = MetricSnapshotService(db).ingest(
        service_id=service_id,
        cpu_percent=payload.cpu_percent,
        memory_percent=payload.memory_percent,
        error_rate=payload.error_rate,
        api_latency_ms=payload.api_latency_ms,
        request_count=payload.request_count,
    )
    return ApiResponse[MetricIngestionResponse](
        success=True,
        data=MetricIngestionResponse(
            snapshot_id=snapshot.id,  # type: ignore[arg-type]  # TYPE-001/002
            service_id=service_id,
            anomaly_detected=False,
            status="received",
        ),
    )
