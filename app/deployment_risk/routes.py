"""Deployment routes (Blueprint v2 Section 2.4).

Routes only verify, validate and delegate to DeploymentService
(Blueprint 3.2). HMAC verification lives in app.deployment_risk.security,
payload parsing in app.deployment_risk.payload_parser, persistence and
async XGBoost dispatch in app.deployment_risk.service.

service_id RESOLUTION (Phase 5 session's deferred decision, resolved
here): a required `service_id` query param on the webhook URL. GitHub
lets you set a distinct payload URL per repository's webhook config
(Settings -> Webhooks -> Payload URL), so the realistic setup is one
webhook per repo pointing at
`https://.../api/v1/deployments/webhook?service_id=<uuid>` — no
fragile repo-name-to-service-name matching, no guessing a mapping
scheme the payload itself doesn't carry. This is additive to the
locked contract (the Request column just says "GitHub payload", no
query string specified either way), not a contract change.

GET /deployments: now reads from PostgreSQL for real via
DeploymentRepository.list_all() — the Phase 3 stub note ("route was
never wired to them") is resolved; JWT auth (added Phase 3/4 final
audit) is unchanged.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.deployment_risk.payload_parser import load_json_object
from app.deployment_risk.schemas import (
    DeploymentListResponse,
    DeploymentResponse,
    DeploymentWebhookResponse,
)
from app.deployment_risk.security import verify_github_signature
from app.deployment_risk.service import DeploymentService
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
    service_id: UUID = Query(
        ...,
        description=(
            "Which SentinelAI service this deployment belongs to. Set this "
            "in the repo's GitHub webhook Payload URL as ?service_id=<uuid>."
        ),
    ),
    db: Session = Depends(get_db),
) -> ApiResponse[DeploymentWebhookResponse]:
    """Verifies the GitHub HMAC signature, then records the deployment
    and dispatches async scoring.

    Auth is the HMAC signature over the raw body (not a bearer token), so
    the raw bytes are read and verified before any JSON parsing.

    TECH DEBT: ML-001 — lines_changed in the scored payload is an estimate,
    not a real diff stat (see payload_parser).
    TECH DEBT: OBS-003 — scoring is async (Blueprint 2.1), so risk_score
    is None in this 202 response. Blueprint 1.5's "< 800ms webhook to
    score displayed" is met on compute (~150ms measured) but has no
    retrieval mechanism yet: no GET /deployments/:id in the locked
    contract, and the `deployment_scored` WebSocket event lands with the
    real-time work in a later phase.
    """
    raw_body = await request.body()
    verify_github_signature(raw_body, request.headers.get("X-Hub-Signature-256"))
    payload = load_json_object(raw_body)

    deployment = DeploymentService(db).record_push(service_id, payload)
    return ApiResponse[DeploymentWebhookResponse](
        success=True,
        data=DeploymentWebhookResponse(
            deployment_id=deployment.id,  # type: ignore[arg-type]
            risk_score=None,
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
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _current_user=Depends(get_current_user),
) -> ApiResponse[DeploymentListResponse]:
    """Reads real deployment rows from PostgreSQL."""
    deployments = DeploymentService(db).list_deployments(service_id, limit)
    return ApiResponse[DeploymentListResponse](
        success=True,
        data=DeploymentListResponse(
            deployments=[DeploymentResponse.model_validate(d) for d in deployments]
        ),
    )
