from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.shared.rate_limit import _FailOpenLimiter, limiter


def test_module_limiter_is_the_fail_open_variant():
    assert isinstance(limiter, _FailOpenLimiter)


def test_route_still_succeeds_when_rate_limit_storage_is_down():
    # BUG-035: an unreachable Redis used to 500 AFTER the handler had run.
    broken = _FailOpenLimiter(
        key_func=get_remote_address,
        storage_uri="redis://127.0.0.1:1/0",
        swallow_errors=True,
    )
    app = FastAPI()
    app.state.limiter = broken
    app.add_middleware(SlowAPIMiddleware)

    @app.get("/ping")
    @broken.limit("5/minute")
    def ping(request: Request) -> dict:
        return {"ok": True}

    assert TestClient(app).get("/ping").status_code == 200
