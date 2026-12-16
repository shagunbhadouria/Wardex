"""Real connectivity checks for GET /health (Blueprint v2 2.4, Rule R-89).

Closes TECH DEBT OBS-001: /health previously returned a hardcoded
"starting"/{"api": "healthy"} status regardless of whether the DB,
Redis, or Celery workers were actually reachable — exactly the failure
mode R-89 warns about ("a health check that returns 200 while the DB
connection pool is exhausted is not a health check"). The DB and Redis
clients this needs (app.database, app.shared.redis_client) were built
in Phase 3/4; this module was the piece deferred to Phase 5 once they
existed.

LLM connectivity was intentionally absent before Phase 7 (there was no
LLM client to probe). It is present now as `llm` (provider-neutral, not
`groq`) and reports "not_configured" rather than a fabricated "healthy"
when no real key is set (R-07, R-89).
"""

import time

from sqlalchemy import text

from app.celery_app import celery
from app.database import SessionLocal
from app.shared.constants import CACHE_TTL_CELERY_HEALTH, CACHE_TTL_HEALTH
from app.shared.llm_probe import probe_status
from app.shared.redis_client import redis_client

#: (monotonic timestamp, status) of the last LLM probe. A process-local
#: cache rather than Redis on purpose: /health is infrastructure tooling
#: and must not depend on Redis being up to answer a question about
#: whether Redis is up.
_llm_status_cache: dict[str, tuple[float, str]] = {}

#: (monotonic timestamp, status) of the last Celery worker probe. Celery's
#: control.ping takes ~0.5s even on a healthy worker, which would push
#: /health past the 200 ms p95 KPI under load; a short process-local cache
#: keeps the probe honest (still real, just not on every request) while
#: staying fast. Process-local on purpose, same rationale as the LLM cache.
_celery_status_cache: dict[str, tuple[float, str]] = {}


def check_database() -> str:
    """Returns "healthy" or "unhealthy" based on a real query round-trip."""
    try:
        db = SessionLocal()
    except Exception:  # noqa: BLE001 — a broken session factory means unhealthy
        return "unhealthy"
    try:
        db.execute(text("SELECT 1"))
        return "healthy"
    except Exception:  # noqa: BLE001 — any DB failure means unhealthy
        return "unhealthy"
    finally:
        db.close()


def check_redis() -> str:
    """Returns "healthy" or "unhealthy" based on a real PING round-trip."""
    try:
        if redis_client.ping():
            return "healthy"
        return "unhealthy"
    except Exception:  # noqa: BLE001 — connection errors mean unhealthy
        return "unhealthy"


def check_celery() -> str:
    """Returns "healthy" if at least one worker responds to a broadcast ping.

    Uses Celery's built-in control.ping with a short timeout rather than
    dispatching a real task — this must stay fast (R-89 is about a
    health probe, not a job), and a task round-trip would depend on
    queue depth, which isn't what "is a worker up" should measure.
    "unhealthy" also covers the honest case where no worker is running
    at all (empty response), not just a connection error.

    The result is cached for CACHE_TTL_CELERY_HEALTH seconds: a single
    ping takes ~0.5s even on a healthy worker, so probing on every
    request would blow the 200 ms p95 KPI (Rule R-79). The cache is
    process-local and short-lived, so a worker outage is still reported
    within a few seconds.
    """
    cached = _celery_status_cache.get("celery")
    if cached is not None and (time.monotonic() - cached[0]) < CACHE_TTL_CELERY_HEALTH:
        return cached[1]
    try:
        replies = celery.control.ping(timeout=0.5)
        status = "healthy" if replies else "unhealthy"
    except Exception:  # noqa: BLE001 — broker unreachable means unhealthy
        status = "unhealthy"
    _celery_status_cache["celery"] = (time.monotonic(), status)
    return status


def check_llm() -> str:
    """ "not_configured" | "healthy" | "unhealthy", cached for 60s.

    Phase 7 (5.9). Cached because /health is probed continuously by both
    the container healthcheck and load balancers; an external HTTPS round
    trip on every probe would make our own health endpoint slow and would
    rate-limit us against the provider's free tier.
    """
    cached = _llm_status_cache.get("llm")
    if cached is not None and (time.monotonic() - cached[0]) < CACHE_TTL_HEALTH:
        return cached[1]
    status = probe_status()
    _llm_status_cache["llm"] = (time.monotonic(), status)
    return status


def get_service_health() -> dict[str, str]:
    """Runs all connectivity checks and returns the {service: status} map.

    The fourth Blueprint key was `groq`; it is `llm` here because the
    client speaks a provider-neutral protocol (author-approved deviation).
    """
    return {
        "api": "healthy",
        "db": check_database(),
        "redis": check_redis(),
        "celery": check_celery(),
        "llm": check_llm(),
    }
