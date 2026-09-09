"""Chaos engineering routes (Blueprint v2 Section 2.4).

Scenario injection logic (Phase 11's actual chaos scenarios) is still a
stub — this phase closes TECH DEBT: SEC-002 by wiring the admin-only
JWT auth and rate limit the locked contract requires, without
prematurely building the fault-injection logic that belongs to Phase 11.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, status

from app.auth.dependencies import CurrentUser, require_role
from app.chaos.schemas import ChaosInjectRequest, ChaosInjectResponse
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
    _current_user: CurrentUser = Depends(require_role(ROLE_ADMIN)),
) -> ApiResponse[ChaosInjectResponse]:
    """Auth/RBAC closed (TECH DEBT SEC-002 resolved this phase) — 403 for
    any non-admin caller, 401 for missing/invalid token, 429 past 5/min.

    Actual scenario injection (the 2 chaos scenarios: high-error-rate,
    memory-leak — Blueprint v2 Section 4.2 Phase 11) is still a stub;
    that's real infrastructure-fault logic, out of Phase 4's scope.
    """
    return ApiResponse[ChaosInjectResponse](
        success=True,
        data=ChaosInjectResponse(started_at=datetime.now(timezone.utc)),
    )
