"""Incident routes (Blueprint v2 Section 2.4).

Phase 2 stubs: accept the locked request/response shape, return the
standard envelope. LangGraph analysis (Phase 7), Correlation Guard,
and postmortem generation are wired up in later phases — see R-69/R-77.

TECH DEBT FIX (Phase 3/4 final audit): JWT auth was missing from all
three routes despite the locked contract requiring it unconditionally
on each — added here even though the underlying data is still stub
content, since an unauthenticated endpoint is a real gap independent
of whether the business logic behind it exists yet.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.auth.dependencies import get_current_user
from app.incident_analysis.schemas import (
    IncidentDetail,
    IncidentListResponse,
    IncidentResolveRequest,
    IncidentResolveResponse,
)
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
    status_filter: str | None = None,
    severity: str | None = None,
    limit: int = 50,
    _current_user=Depends(get_current_user),
) -> ApiResponse[IncidentListResponse]:
    """Phase 2 stub — reads from PostgreSQL are wired up in a later phase."""
    return ApiResponse[IncidentListResponse](
        success=True,
        data=IncidentListResponse(incidents=[], total=0),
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
    _current_user=Depends(get_current_user),
) -> ApiResponse[IncidentDetail]:
    """Phase 2 stub — reads from PostgreSQL are wired up in a later phase."""
    return ApiResponse[IncidentDetail](
        success=True,
        data=IncidentDetail(),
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
    _current_user=Depends(get_current_user),
) -> ApiResponse[IncidentResolveResponse]:
    """Phase 2 stub — postmortem generation (one Groq call) is wired up
    once the LLM pipeline exists in Phase 7."""
    return ApiResponse[IncidentResolveResponse](
        success=True,
        data=IncidentResolveResponse(incident=None, postmortem=None),
    )
