"""Service routes (Blueprint v2 Section 2.4).

Metric ingestion endpoints (GET/POST /services/:id/metrics) moved to
app.ingestion.routes in the Phase 3 cycle fix — this module now only
owns the Service resource itself, so it no longer needs to import
anything from app.ingestion (Rule R-48: dependencies flow downward).

TECH DEBT FIX (Phase 3/4 final audit): same class of gap as
app.ingestion.routes — JWT auth was never actually wired onto either
route here despite the locked contract requiring it on both (GET
100/min, POST 20/min). Confirmed live before this fix: both endpoints
accepted zero-credential requests.
"""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.services.schemas import ServiceCreate, ServiceListResponse, ServiceResponse
from app.services.service import ServiceService
from app.shared.rate_limit import limiter
from app.shared.types import ApiResponse

router = APIRouter(prefix="/services", tags=["Services"])


@router.get(
    "",
    response_model=ApiResponse[ServiceListResponse],
    summary="List all connected services",
)
@limiter.limit("100/minute")
async def list_services(
    request: Request,
    db: Session = Depends(get_db),
    _current_user=Depends(get_current_user),
) -> ApiResponse[ServiceListResponse]:
    services = ServiceService(db).list_services()
    return ApiResponse[ServiceListResponse](
        success=True,
        data=ServiceListResponse(
            services=[ServiceResponse.model_validate(s) for s in services]
        ),
    )


@router.post(
    "",
    response_model=ApiResponse[ServiceResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Register a new service",
)
@limiter.limit("20/minute")
async def create_service(
    request: Request,
    payload: ServiceCreate,
    db: Session = Depends(get_db),
    _current_user=Depends(get_current_user),
) -> ApiResponse[ServiceResponse]:
    service = ServiceService(db).create_service(
        name=payload.name, environment=payload.environment
    )
    return ApiResponse[ServiceResponse](
        success=True, data=ServiceResponse.model_validate(service)
    )
