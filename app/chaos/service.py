"""Chaos engineering service (Blueprint v2 Phase 11, Rule R-80).

Two chaos scenarios are supported:
- high-error-rate: ingests metric snapshots with an anomalously high
  error rate for the target service, through the real ingestion path
  (MetricSnapshotService.ingest -> Celery scoring -> incident detection).
- memory-leak: ingests metric snapshots with steadily climbing memory
  pressure for the target service, through the same real ingestion path.

Each scenario drives a short burst of synthetic snapshots synchronously
when injected, so detection, analysis, and the correlation guard run end
to end. Scenario lifetime/state is stored in Redis with a TTL (P11-3);
there is no module-level dict and no threading.Timer, so state survives
across worker processes and restarts until the TTL expires.

Failure modes are non-fatal: a bad scenario name raises ValueError (mapped
to HTTP 422 by the route); ingestion failures (e.g. unknown service) are
logged and do not fail injection.
"""

import json
import time
from typing import Any, Optional
from uuid import UUID

from app.database import SessionLocal
from app.ingestion.service import MetricSnapshotService
from app.shared.logging import logger
from app.shared.redis_client import redis_client

_CHAOS_KEY_PREFIX = "chaos:scenario:"
_SCENARIOS = ("high-error-rate", "memory-leak")
_SNAPSHOT_COUNT = 2


def _key(scenario: str) -> str:
    return f"{_CHAOS_KEY_PREFIX}{scenario}"


def _metric_values(scenario: str, index: int) -> dict[str, Any]:
    if scenario == "high-error-rate":
        return {
            "cpu_percent": 45.0,
            "memory_percent": 55.0,
            "error_rate": 0.8,
            "api_latency_ms": 250.0,
            "request_count": 100,
        }
    # memory-leak: steadily climbing memory pressure.
    return {
        "cpu_percent": 40.0,
        "memory_percent": 60.0 + (index * 15.0),
        "error_rate": 0.05,
        "api_latency_ms": 120.0,
        "request_count": 100,
    }


def _drive_stream(scenario: str, service_id: UUID) -> None:
    """Ingest a short burst of anomalous snapshots through the real path."""
    for index in range(_SNAPSHOT_COUNT):
        try:
            db = SessionLocal()
            try:
                MetricSnapshotService(db).ingest(
                    service_id=service_id,
                    **_metric_values(scenario, index),
                )
            finally:
                db.close()
        except Exception as exc:  # noqa: BLE001 - chaos must not break ingestion
            logger.warn(
                "chaos.ingest_failed",
                scenario=scenario,
                service_id=str(service_id),
                error=str(exc),
            )


def inject(scenario: str, service_id: UUID, duration_seconds: int) -> dict:
    """Start a chaos scenario and return a scenario_id + started_at.

    The returned dict is the ChaosInjectResponse shape.
    """
    if scenario not in _SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario}")

    start = time.time()
    end = start + duration_seconds

    state = {
        "scenario": scenario,
        "service_id": str(service_id),
        "started_at": start,
        "duration_seconds": duration_seconds,
        "end": end,
    }
    redis_client.setex(_key(scenario), duration_seconds, json.dumps(state))

    # Drive the synthetic metric stream synchronously so detection,
    # analysis, and the guard run end to end.
    _drive_stream(scenario, service_id)

    return {"scenario_id": scenario, "started_at": start}


def get_status(scenario: str) -> Optional[dict]:
    """Return the current state of a chaos scenario, or None."""
    raw = redis_client.get(_key(scenario))
    if raw is None:
        return None
    try:
        entry = json.loads(raw)
    except (TypeError, ValueError):
        return None
    now = time.time()
    remaining = max(0, int(entry["end"] - now))
    return {
        "scenario": scenario,
        "started_at": entry["started_at"],
        "duration_seconds": entry["duration_seconds"],
        "remaining_seconds": remaining,
        "active": remaining > 0,
    }


def clear_all() -> None:
    """Reset chaos state in Redis (useful for test suites)."""
    for key in redis_client.keys(f"{_CHAOS_KEY_PREFIX}*"):
        redis_client.delete(key)
