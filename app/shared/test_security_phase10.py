"""P10-4: rate limits on every public endpoint, explicit CORS, input checks."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.config import settings
from app.main import app
from app.shared.middleware import register_error_handlers
from app.shared.rate_limit import limiter

_BLUEPRINT_LIMITS = {
    "app.auth.routes.google_auth": 20,
    "app.auth.routes.refresh_token": 30,
    "app.services.routes.list_services": 100,
    "app.services.routes.create_service": 20,
    "app.ingestion.routes.get_service_metrics": 100,
    "app.ingestion.routes.ingest_service_metrics": 1000,
    "app.deployment_risk.routes.deployment_webhook": 100,
    "app.deployment_risk.routes.list_deployments": 100,
    "app.incident_analysis.routes.list_incidents": 100,
    "app.incident_analysis.routes.get_incident": 200,
    "app.incident_analysis.routes.resolve_incident": 20,
    "app.chaos.routes.inject_chaos": 5,
    "app.main.health_check": 200,
}


def test_every_public_endpoint_has_its_blueprint_rate_limit() -> None:
    registered = limiter._route_limits  # type: ignore[attr-defined]
    for endpoint, per_minute in _BLUEPRINT_LIMITS.items():
        assert endpoint in registered, f"{endpoint} has no rate limit"
        limits = [getattr(item, "limit", str(item)) for item in registered[endpoint]]
        assert any(
            str(per_minute) in str(limit) and "minute" in str(limit)
            for limit in limits
        ), f"{endpoint}: {limits}"


def test_third_request_over_limit_gets_429_envelope() -> None:
    """A limiter app with memory storage: 429 uses the contract envelope."""
    test_app = FastAPI()
    register_error_handlers(test_app)
    memory_limiter = Limiter(
        key_func=get_remote_address, storage_uri="memory://"
    )
    test_app.state.limiter = memory_limiter
    test_app.add_middleware(SlowAPIMiddleware)

    def _limit_handler(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, RateLimitExceeded)
        return JSONResponse(
            status_code=429,
            content={
                "success": False,
                "data": None,
                "error": {
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": "Too many requests.",
                    "fields": None,
                },
                "meta": {"request_id": "test"},
            },
        )

    test_app.add_exception_handler(RateLimitExceeded, _limit_handler)

    @test_app.get("/public")
    @memory_limiter.limit("2/minute")
    async def public(request: Request) -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(test_app)
    assert client.get("/public").status_code == 200
    assert client.get("/public").status_code == 200
    response = client.get("/public")
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


def test_cors_allows_only_configured_origins() -> None:
    client = TestClient(app)
    allowed = client.get(
        "/health", headers={"Origin": settings.FRONTEND_URL}
    )
    assert (
        allowed.headers.get("access-control-allow-origin")
        == settings.FRONTEND_URL
    )
    foreign = client.get(
        "/health", headers={"Origin": "http://evil.example"}
    )
    assert "access-control-allow-origin" not in foreign.headers


def test_invalid_body_returns_422_validation_envelope() -> None:
    client = TestClient(app)
    response = client.post("/api/v1/auth/google", json={})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "Traceback" not in response.text
