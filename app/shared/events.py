"""Redis pub/sub publisher for dashboard events (Blueprint v2 2.2/2.4).

Celery workers run in a separate process from the API, so an event raised
during async work cannot be delivered in-process. Redis is already the
broker and cache (Blueprint 2.2: "Celery broker + WebSocket pub/sub +
query cache in one service"), so publishing here and subscribing in
app.realtime.routes is the minimal correct design — no extra infrastructure
and no in-memory connection registry that a second worker process would
never see.

Wire format is one envelope around the Blueprint's exact payload:

    {"event": "<name>", "data": {<Blueprint 2.4 payload>}, "timestamp": iso}

Publishing failures are logged and returned as False, never raised: an
incident that was correctly analysed and persisted must not be re-run
(or worse, marked failed) because a dashboard socket didn't get the update.
"""

import json
from datetime import datetime, timezone
from typing import Any

from app.shared.constants import DASHBOARD_EVENTS_CHANNEL
from app.shared.logging import logger
from app.shared.redis_client import redis_client

#: Event names from Blueprint v2 Section 2.4 (Phase 7 subset — no
#: `healing_action`, which belongs to Phase 8).
ANOMALY_DETECTED = "anomaly_detected"
ANALYSIS_STATUS = "analysis_status"
INCIDENT_DIAGNOSED = "incident_diagnosed"
DEPLOYMENT_SCORED = "deployment_scored"
HEALING_ACTION = "healing_action"  # Phase 8: three-gate evaluation result
CHAOS_INJECT_FAILED = "chaos_inject_failed"  # Phase 11: inject stream failed

DEFAULT_TIMEOUT_SECONDS = 10


def build_event_message(event: str, payload: dict[str, Any]) -> str:
    """Serializes one event for Redis. UUIDs/datetimes become strings.

    Kept separate from `publish_event` so tests can assert the exact wire
    format without a Redis connection, and so the WebSocket layer and the
    publisher cannot disagree about the envelope.
    """
    return json.dumps(
        {
            "event": event,
            "data": payload,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        default=str,
    )


def publish_event(event: str, payload: dict[str, Any]) -> bool:
    """Publishes one dashboard event. Returns False (logged) on failure."""
    try:
        channel = DASHBOARD_EVENTS_CHANNEL
        message = build_event_message(event, payload)
        redis_client.publish(channel, message)
    except Exception as exc:  # noqa: BLE001 — a missed UI update is not fatal
        logger.error(
            "events.publish_failed",
            event=event,
            error=str(exc),
            channel=DASHBOARD_EVENTS_CHANNEL,
        )
        return False
    return True
