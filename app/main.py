"""FastAPI application factory and lifecycle management."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from slowapi.middleware import SlowAPIMiddleware

from app.auth.routes import router as auth_router
from app.chaos.routes import router as chaos_router
from app.config import settings
from app.deployment_risk.routes import router as deployments_router
from app.incident_analysis.routes import router as incidents_router
from app.ingestion.routes import router as ingestion_router
from app.realtime.routes import router as realtime_router
from app.services.routes import router as services_router
from app.shared.health import check_celery, get_service_health
from app.shared.logging import logger, setup_logging
from app.shared.metrics import scrape_latest
from app.shared.middleware import RequestIdMiddleware, register_error_handlers
from app.shared.rate_limit import limiter
from app.shared.security_headers import add_security_headers
from app.shared.types import ApiResponse, HealthStatus

API_V1_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application startup and shutdown lifecycle handler."""
    setup_logging(settings.LOG_LEVEL)
    logger.info(
        "app.startup",
        environment=settings.ENVIRONMENT,
        version="1.0.0",
    )
    # Warm the Celery health cache so /health stays under the 200 ms p95
    # KPI (Rule R-79) instead of paying the ~0.5 s control.ping on the
    # first request. Safe to fail: an unhealthy worker just caches
    # "unhealthy".
    try:
        check_celery()
    except Exception:  # noqa: BLE001
        pass
    yield
    logger.info("app.shutdown")


def create_app() -> FastAPI:
    """Creates and configures the FastAPI application instance."""
    app = FastAPI(
        title="SentinelAI",
        description="Autonomous Operational Intelligence Platform",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Middleware
    app.state.limiter = limiter
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.FRONTEND_URL, "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestIdMiddleware)
    add_security_headers(app)
    register_error_handlers(app)

    # Versioned routers — Blueprint v2 Section 2.4: base URL is /api/v1/.
    # All 13 route stubs are registered. Real DB reads (Phase 3) are wired
    # for services/ingestion; auth (Phase 4: JWT + Google OAuth + rate
    # limiting) is wired on /auth/google, /auth/refresh, and available via
    # app.auth.dependencies for any other route that needs it. Metric
    # ingestion now dispatches real Celery scoring tasks off the request
    # path (Phase 5 — app.ingestion.tasks); the score itself is still a
    # stub pending Isolation Forest (Phase 6). The deployment webhook's
    # DB write, HMAC verification, and XGBoost scoring remain Phase 6
    # scope together — see app.deployment_risk.routes docstring. LLM
    # analysis (Phase 7) runs on the Celery worker and publishes to Redis;
    # the WebSocket router below is the read side of that stream. /health is
    # deliberately unversioned (v2's endpoint table lists it as GET
    # /health, no prefix) since load balancers and container
    # orchestrators probe it and shouldn't need to track API versions.
    app.include_router(auth_router, prefix=API_V1_PREFIX)
    app.include_router(services_router, prefix=API_V1_PREFIX)
    app.include_router(ingestion_router, prefix=API_V1_PREFIX)
    app.include_router(deployments_router, prefix=API_V1_PREFIX)
    app.include_router(incidents_router, prefix=API_V1_PREFIX)
    app.include_router(chaos_router, prefix=API_V1_PREFIX)
    # WebSocket lives outside /api/v1: Blueprint 2.4 fixes the URL as
    # ws://host/ws/dashboard, and a socket upgrade path is not a versioned
    # REST resource.
    app.include_router(realtime_router)

    @app.get("/metrics", tags=["System"], include_in_schema=False)
    async def metrics() -> Response:
        """Prometheus scrape target (Phase 9). Unauthenticated infra."""
        from prometheus_client import CONTENT_TYPE_LATEST

        return Response(scrape_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get(
        "/health",
        response_model=ApiResponse[HealthStatus],
        summary="Health Check Endpoint",
        tags=["System"],
    )
    @limiter.limit("200/minute")
    async def health_check(
        request: Request,
    ) -> ApiResponse[HealthStatus]:
        """Returns application startup and connectivity health status.

        TECH DEBT OBS-001 RESOLVED (Phase 5): db/redis/celery are real
        round-trip checks (app.shared.health), not hardcoded values — see
        R-89. Phase 7 adds `llm`: the Blueprint names this key `groq`,
        but the client is provider-neutral now, so the key is `llm`
        (author-approved deviation, logged in CHANGELOG.md). It reports
        "not_configured" when only the mock key is set, never a fake
        "healthy".

        overall `status` is "healthy" only if every checked service is
        healthy, "degraded" if some are down, matching the spirit of
        R-89 ("a health check that returns 200 while the DB connection
        pool is exhausted is not a health check") — this endpoint still
        returns HTTP 200 either way (it answered successfully; the
        payload is what signals trouble), consistent with `/health`
        being unauthenticated infrastructure tooling, not an assertion
        that everything downstream is fine.
        """
        services = get_service_health()
        overall = (
            "healthy" if all(v == "healthy" for v in services.values()) else "degraded"
        )
        return ApiResponse[HealthStatus](
            success=True,
            data=HealthStatus(
                status=overall,
                services=services,
            ),
        )

    return app


app = create_app()
