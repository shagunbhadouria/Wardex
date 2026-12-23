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
_SNAPSHOT_COUNT = 3

# Healthy rows ingested before each burst (BUG-030) so the Guard always has a
# baseline of its own. Scores +0.19 against the real model (normal traffic).
_WARMUP_COUNT = 3
_HEALTHY_VALUES: dict[str, Any] = {
    "cpu_percent": 38.0,
    "memory_percent": 50.0,
    "error_rate": 0.1,
    "api_latency_ms": 120.0,
    "request_count": 100,
}

# Offline IsolationForest scores vs ANOMALY_THRESHOLD (-0.1): point 1 sits
# just on the normal side, points 2-3 are flagged (-0.155, -0.207), so the
# 2-snapshot incident confirmation rule is met.
_MEMORY_LEAK_RAMP = (
    (55.0, 75.0, 2.0, 600.0),
    (62.0, 86.0, 6.0, 1300.0),
    (70.0, 96.0, 12.0, 2400.0),
)


def _key(scenario: str) -> str:
    return f"{_CHAOS_KEY_PREFIX}{scenario}"


def _metric_values(scenario: str, index: int) -> dict[str, Any]:
    if scenario == "high-error-rate":
        return {
            "cpu_percent": 70.0,
            "memory_percent": 70.0,
            "error_rate": 15.0,
            "api_latency_ms": 2500.0,
            "request_count": 100,
        }
    # memory-leak: memory climbs with correlated cpu/latency/error rise.
    cpu, mem, err, lat = _MEMORY_LEAK_RAMP[min(index, len(_MEMORY_LEAK_RAMP) - 1)]
    return {
        "cpu_percent": cpu,
        "memory_percent": mem,
        "error_rate": err,
        "api_latency_ms": lat,
        "request_count": 100,
    }


def _drive_stream(scenario: str, service_id: UUID) -> None:
    """Ingest healthy warm-up rows, then an anomalous burst, via the real path.

    BUG-030: the Guard measures deviation against healthy rows in the last 60
    minutes. Without its own warm-up a run only passed if an earlier run had
    left healthy rows behind, so the outcome depended on hidden state.
    """
    burst = [_metric_values(scenario, i) for i in range(_SNAPSHOT_COUNT)]
    for values in [_HEALTHY_VALUES] * _WARMUP_COUNT + burst:
        try:
            db = SessionLocal()
            try:
                MetricSnapshotService(db).ingest(
                    service_id=service_id,
                    **values,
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
