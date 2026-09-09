"""Deployment routes (Blueprint v2 Section 2.4).

Phase 2 stubs: accept the locked request/response shape, return the
standard envelope. GitHub HMAC verification and XGBoost risk scoring
are wired up in Phase 6 — see R-69/R-77. DB reads for GET /deployments
are still a stub too (Phase 3's ORM/repository for this table exist —
deployment_risk/models.py, repository.py — but the route itself was
never wired to them; that's separate, later-phase scope, not fixed
here).

TECH DEBT FIX (Phase 3/4 final audit): JWT auth was missing from
GET /deployments despite the locked contract requiring it
unconditionally — the requirement doesn't wait for the underlying data
to be real. Added here even though the route still returns a stub
empty list, since an unauthenticated endpoint is a real gap regardless
of whether the data behind it is fake yet.

GitHub HMAC verification on POST /webhook is intentionally still
missing — that's real signature-verification logic (R-54), a
meaningfully different kind of work than attaching an existing
Depends(), and is Phase 6 scope per this file's own docstring, not
something to bolt on incompletely here.
"""

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, status

from app.auth.dependencies import get_current_user
from app.deployment_risk.schemas import (
    DeploymentListResponse,
    DeploymentWebhookResponse,
)
from app.shared.rate_limit import limiter
from app.shared.types import ApiResponse

router = APIRouter(prefix="/deployments", tags=["Deployments"])


@router.post(
    "/webhook",
    response_model=ApiResponse[DeploymentWebhookResponse],
    status_code=status.HTTP_202_ACCEPTED,
    summary="GitHub Actions deployment webhook receiver",
)
@limiter.limit("100/minute")
async def deployment_webhook(
    request: Request,
) -> ApiResponse[DeploymentWebhookResponse]:
    """Phase 2 stub — HMAC signature verification (R-54) and XGBoost
    scoring are wired up in Phase 6. This stub only acknowledges receipt.

    Deliberately NOT gated behind get_current_user/require_api_key:
    the contract specifies GitHub HMAC auth here, a distinct mechanism
    (signature over the raw request body, not a bearer credential) that
    doesn't exist yet — adding JWT or API-key auth instead would
    contradict the locked contract rather than complete it.
    """
    if await request.body():
        await request.json()
    return ApiResponse[DeploymentWebhookResponse](
        success=True,
        data=DeploymentWebhookResponse(
            deployment_id=uuid4(),
            risk_score=0.0,
            risk_explanation=None,
        ),
    )


@router.get(
    "",
    response_model=ApiResponse[DeploymentListResponse],
    summary="List deployments, optionally filtered by service",
)
@limiter.limit("100/minute")
async def list_deployments(
    request: Request,
    service_id: UUID | None = None,
    limit: int = 50,
    _current_user=Depends(get_current_user),
) -> ApiResponse[DeploymentListResponse]:
    """Phase 2 stub — reads from PostgreSQL are wired up in a later
    phase. JWT auth added in the Phase 3/4 final audit; response body
    is still a hardcoded empty list either way."""
    return ApiResponse[DeploymentListResponse](
        success=True,
        data=DeploymentListResponse(deployments=[]),
    )
