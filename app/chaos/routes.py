"""Chaos engineering routes (Blueprint v2 Phase 11).

Scenario injection logic lives in app.chaos.service. This module is
transport only: it validates input, delegates to the service, and maps
service outcomes to HTTP responses. See app.chaos.service's docstring
for the full reasoning on failure modes.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import CurrentUser, require_role
from app.chaos import service as chaos_service
from app.chaos.schemas import ChaosInjectRequest, ChaosInjectResponse
from app.database import get_db
from app.shared.constants import ROLE_ADMIN
from app.shared.rate_limit import limiter
from app.shared.types import ApiResponse

router = APIRouter(prefix="/chaos", tags=["Chaos"])


@router.post(
    "/inject",
    response_model=ApiResponse[ChaosInjectResponse],
    status_code=status.HTTP_200_OK,
    summary="Inject a chaos engineering scenario (admin only)",
)
@limiter.limit("5/minute")
async def inject_chaos(
    request: Request,
    payload: ChaosInjectRequest,
    db: Session = Depends(get_db),
    _current_user: CurrentUser = Depends(require_role(ROLE_ADMIN)),
) -> ApiResponse[ChaosInjectResponse]:
    """Starts a chaos scenario. RBAC: admin only, 5/min rate limit.

    Returns 200 with scenario_id + started_at on success.
    Unknown scenario names return 422 VALIDATION_ERROR.
    """
    try:
        chaos_service.inject(
            scenario=payload.scenario,
            service_id=payload.service_id,
            duration_seconds=payload.duration_seconds,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return ApiResponse[ChaosInjectResponse](
        success=True,
        data=ChaosInjectResponse(started_at=datetime.now(timezone.utc)),
    )
