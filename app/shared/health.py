"""Real connectivity checks for GET /health (Blueprint v2 2.4, Rule R-89).

Closes TECH DEBT OBS-001: /health previously returned a hardcoded
"starting"/{"api": "healthy"} status regardless of whether the DB,
Redis, or Celery workers were actually reachable — exactly the failure
mode R-89 warns about ("a health check that returns 200 while the DB
connection pool is exhausted is not a health check"). The DB and Redis
clients this needs (app.database, app.shared.redis_client) were built
in Phase 3/4; this module was the piece deferred to Phase 5 once they
existed.

Groq (LLM provider) connectivity is intentionally NOT checked here —
Groq integration doesn't exist until Phase 7 (Incident Analysis). The
locked contract's shape ({ status, services: { db, redis, celery,
groq } }) is honored by omitting the key entirely rather than faking a
"healthy" value for a client that isn't built (R-07: no silent stubs).
"""

from sqlalchemy import text

from app.celery_app import celery
from app.database import SessionLocal
from app.shared.redis_client import redis_client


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
    """
    try:
        replies = celery.control.ping(timeout=1.0)
        return "healthy" if replies else "unhealthy"
    except Exception:  # noqa: BLE001 — broker unreachable means unhealthy
        return "unhealthy"


def get_service_health() -> dict[str, str]:
    """Runs all connectivity checks and returns the {service: status} map."""
    return {
        "api": "healthy",
        "db": check_database(),
        "redis": check_redis(),
        "celery": check_celery(),
    }
