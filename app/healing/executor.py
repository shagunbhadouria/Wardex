"""Executes a remediation action when all three gates pass (Phase 8).

container_restart: restarts the container that carries this service's
restart labels (D7). The socket is mounted in docker-compose.yml for the
worker, which is root-equivalent on the host, so a container name is NEVER
built from the user-supplied service name — a service called `postgres`
must not be able to reach the database container. Only containers labelled
`wardex.restartable=true` and `wardex.service=<name>` are eligible.
resource_scale_up: NOT recorded as executed; scaling is an operator
action in this compose setup (no orchestrator to call). The gates can
pass, but nothing ran, so `executed` stays False.
alert_escalation: NOT recorded as executed; notification only. The
gates can pass, but nothing ran, so `executed` stays False.

Execution failures are logged and returned, never raised: the
remediations row stays truthful (executed=True only when an action
really ran, success stays NULL until the recovery check decides it — P8-1).
"""

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.healing.models import Remediation
from app.shared.logging import logger

#: Labels that mark a container as eligible for automated restart (D7).
RESTARTABLE_LABEL = "wardex.restartable"
SERVICE_LABEL = "wardex.service"
#: R-65: the socket gives the worker root-equivalent control of the host.
SOCKET_RISK_NOTE = (
    "The worker mounts /var/run/docker.sock (root-equivalent). Restart is "
    "limited to containers labelled wardex.restartable=true, and target "
    "selection never derives a name from user input."
)


def _find_restartable_container(service_name: str) -> Any:
    """Returns the one labelled container for this service, or None."""
    import docker  # noqa: PLC0415 — optional at import time

    client = docker.from_env()
    containers = client.containers.list(
        filters={
            "label": [
                f"{RESTARTABLE_LABEL}=true",
                f"{SERVICE_LABEL}={service_name}",
            ]
        }
    )
    if len(containers) != 1:
        logger.error(
            "healing.restart_target_not_unique",
            service=service_name,
            matches=len(containers),
        )
        return None
    return containers[0]


def _restart_container(service_name: str) -> bool:
    """Restart the labelled container for this service. False on any failure."""
    try:
        container = _find_restartable_container(service_name)
        if container is None:
            return False
        container.restart()
        return True
    except Exception as exc:  # noqa: BLE001 — logged, never fatal
        logger.error(
            "healing.restart_failed",
            service=service_name,
            error=str(exc),
        )
        return False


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
        ok = _restart_container(service_name)
    elif action in ("resource_scale_up", "alert_escalation"):
        # Gates passed, but this is an operator action. Nothing ran, so it
        # must not be stored as executed.
        ok = False
    else:
        logger.warn("healing.unknown_action", action=action)
        ok = False

    remediation.executed = bool(ok)  # type: ignore[assignment]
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
