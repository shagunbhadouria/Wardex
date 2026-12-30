"""Incident routes (Blueprint v2 Section 2.4).

Phase 7 replaces the three Phase 2 stubs with real behavior: list, detail
and resolve now read/write PostgreSQL through IncidentService. Routes only
validate input, call the service and shape the response envelope — no
business logic, no SQL (Blueprint 3.2 / R-48).

The `status` query parameter matches the locked contract (`?status`). The
previous stub accepted only `status_filter`, which was a contract mismatch
rather than a decision; both names are accepted now so any client built
against the stub keeps working (R-14) while the contract name works too.
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.incident_analysis.enums import IncidentStatus, Severity
from app.incident_analysis.schemas import (
    IncidentDetail,
    IncidentListResponse,
    IncidentResolveRequest,
    IncidentResolveResponse,
    IncidentSummary,
)
from app.incident_analysis.service import IncidentService
from app.shared.rate_limit import limiter
from app.shared.types import ApiResponse

router = APIRouter(prefix="/incidents", tags=["Incidents"])


@router.get(
    "",
    response_model=ApiResponse[IncidentListResponse],
    summary="List incidents, optionally filtered by status/severity",
)
@limiter.limit("100/minute")
async def list_incidents(
    request: Request,
    status: Optional[IncidentStatus] = None,
    status_filter: Optional[IncidentStatus] = None,
    severity: Optional[Severity] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _current_user=Depends(get_current_user),
) -> ApiResponse[IncidentListResponse]:
    effective_status = status or status_filter
    incidents, total = IncidentService(db).list_incidents(
        status=effective_status.value if effective_status else None,
        severity=severity.value if severity else None,
        limit=limit,
    )
    return ApiResponse[IncidentListResponse](
        success=True,
        data=IncidentListResponse(
            incidents=[IncidentSummary.model_validate(i) for i in incidents],
            total=total,
        ),
    )


@router.get(
    "/{incident_id}",
    response_model=ApiResponse[IncidentDetail],
    summary="Get full incident detail",
)
@limiter.limit("200/minute")
async def get_incident(
    request: Request,
    incident_id: UUID,
    db: Session = Depends(get_db),
    _current_user=Depends(get_current_user),
) -> ApiResponse[IncidentDetail]:
    detail = IncidentService(db).get_detail(incident_id)
    return ApiResponse[IncidentDetail](
        success=True,
        data=IncidentDetail(
            incident=IncidentSummary.model_validate(detail["incident"]),
            remediations=detail["remediations"],
            llm_calls=detail["llm_calls"],
            similar_past=detail["similar_past"],
        ),
    )


@router.post(
    "/{incident_id}/resolve",
    response_model=ApiResponse[IncidentResolveResponse],
    summary="Mark an incident resolved and generate a postmortem",
)
@limiter.limit("20/minute")
async def resolve_incident(
    request: Request,
    incident_id: UUID,
    payload: IncidentResolveRequest,
    db: Session = Depends(get_db),
    _current_user=Depends(get_current_user),
) -> ApiResponse[IncidentResolveResponse]:
    incident, postmortem = IncidentService(db).resolve(incident_id, payload.notes)
    return ApiResponse[IncidentResolveResponse](
        success=True,
        data=IncidentResolveResponse(
            incident=IncidentSummary.model_validate(incident),
            postmortem=postmortem,
        ),
    )
