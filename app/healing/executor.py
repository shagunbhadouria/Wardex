"""Executes a remediation action when all three gates pass (Phase 8).

container_restart: restarts the sentinelai-api container via the
Docker socket (mounted in docker-compose.yml for the worker).
resource_scale_up: recorded as executed; scaling is an operator
action in this compose setup (no orchestrator to call).
alert_escalation: recorded as executed; notification only.

Execution failures are logged and returned, never raised: the
remediations row stays truthful (executed=True, success=False).
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.healing.models import Remediation
from app.shared.logging import logger


def _restart_container(container_name: str) -> bool:
    """Restart one container by name via Docker. False on any failure."""
    try:
        import docker  # noqa: PLC0415 — optional at import time

        client = docker.from_env()
        container = client.containers.get(container_name)
        container.restart()
        return True
    except Exception as exc:  # noqa: BLE001 — logged, never fatal
        logger.error(
            "healing.restart_failed",
            container=container_name,
            error=str(exc),
        )
        return False


def _container_name_for_service(service_name: str) -> str:
    """Map a monitored service name to its compose container name."""
    return f"sentinelai-{service_name}"


def execute_remediation(
    db: Session,
    *,
    remediation: Remediation,
    service_name: str,
    started_at: Optional[datetime] = None,
) -> bool:
    """Run the gated action and record success + recovery time.

    Returns True when the action ran. Caller sets success after
    checking recovery (is the service healthy again within 15 min);
    here we record executed_at and recovery_time_seconds only.
    """
    action = remediation.action_type
    started = started_at or datetime.now(timezone.utc)

    if action == "container_restart":
        ok = _restart_container(_container_name_for_service(service_name))
    elif action in ("resource_scale_up", "alert_escalation"):
        ok = True  # recorded action; no external system to call
    else:
        logger.warn("healing.unknown_action", action=action)
        ok = False

    remediation.executed = True  # type: ignore[assignment]
    elapsed = int((datetime.now(timezone.utc) - started).total_seconds())
    remediation.recovery_time_seconds = elapsed  # type: ignore[assignment]
    db.flush()
    logger.info(
        "healing.executed",
        remediation_id=str(remediation.id),
        action=action,
        ok=ok,
        recovery_seconds=elapsed,
    )
    return ok


def record_success(
    db: Session,
    *,
    remediation: Remediation,
    success: bool,
) -> Remediation:
    """Persist the recovery verdict (service healthy within 15 min)."""
    remediation.success = success  # type: ignore[assignment]
    db.flush()
    return remediation


def remediation_id_str(remediation: Remediation) -> str:
    rid: UUID = remediation.id  # type: ignore[assignment]
    return str(rid)
