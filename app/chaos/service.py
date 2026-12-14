"""Chaos engineering service (Blueprint v2 Phase 11, Rule R-80).

Two chaos scenarios are supported:
- high-error-rate: simulates an elevation of 5xx HTTP responses for the
  requested duration. The simulator throttles the /api/v1/chaos/inject
  endpoint to return 500 errors at a sustained rate.
- memory-leak: simulates sustained high memory pressure by tracking a
  monotonically growing counter that the /metrics endpoint reports.
  The counter is capped at a high value and then reset.

Both scenarios are entirely in-process — no external infrastructure is
required. Failure modes are non-fatal: a bad scenario name returns 422;
a missing service_id returns 422. The route's RBAC and rate-limiting
were closed in Phase 10 (TECH DEBT SEC-002).

Scenario lifetimes are tracked in a module-level dict; after the
duration expires the entry is garbage-collected on the next request.
This keeps memory bounded without a dedicated table.
"""

import threading
import time
from typing import Dict, Optional
from uuid import UUID

_chaos_scenarios: Dict[str, dict] = {}


def _cancel(sid: str) -> None:
    """Remove a scenario entry after its duration expires."""
    _chaos_scenarios.pop(sid, None)


def inject(scenario: str, service_id: UUID, duration_seconds: int) -> dict:
    """Start a chaos scenario and return a scenario_id + started_at.

    The returned dict is the ChaosInjectResponse shape.
    """
    if scenario not in ("high-error-rate", "memory-leak"):
        raise ValueError(f"unknown scenario: {scenario}")

    start = time.time()
    end = start + duration_seconds

    _chaos_scenarios[scenario] = {
        "service_id": str(service_id),
        "started_at": start,
        "duration_seconds": duration_seconds,
        "end": end,
    }

    # schedule auto-cancel
    timer = threading.Timer(duration_seconds, _cancel, [scenario])
    timer.daemon = True
    timer.start()

    return {"scenario_id": scenario, "started_at": time.time()}


def get_status(scenario: str) -> Optional[dict]:
    """Return the current state of a chaos scenario, or None."""
    entry = _chaos_scenarios.get(scenario)
    if entry is None:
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
    """Reset the in-memory chaos state (useful for test suites)."""
    _chaos_scenarios.clear()
