"""Tests for executor.py (P8-3, P8-6).

The Docker client is mocked: no test may restart a real container, and the
point here is that the target is chosen by LABEL, never by a name built from
the user-supplied service name.
"""

from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.healing.executor import (
    RESTARTABLE_LABEL,
    SERVICE_LABEL,
    _restart_container,
    execute_remediation,
)
from app.healing.models import Remediation
from app.incident_analysis.models import Incident
from app.services.repository import ServiceRepository


def _remediation(db_session, action_type: str) -> Remediation:
    svc = ServiceRepository(db_session).create(
        name=f"exec-svc-{uuid4()}", environment="production"
    )
    incident = Incident(service_id=svc.id, severity="high")
    db_session.add(incident)
    db_session.flush()
    row = Remediation(
        incident_id=incident.id,
        action_type=action_type,
        gate1_passed=True,
        gate2_passed=True,
        gate3_passed=True,
    )
    db_session.add(row)
    db_session.flush()
    return row


class _FakeContainer:
    def __init__(self, name: str = "sentinelai-api") -> None:
        self.name = name
        self.restarted = 0

    def restart(self) -> None:
        self.restarted += 1


class _FakeContainers:
    def __init__(self, found: list[_FakeContainer]) -> None:
        self.found = found
        self.filters: dict | None = None

    def list(self, filters: dict | None = None) -> list[_FakeContainer]:
        self.filters = filters
        return self.found


def _fake_docker(containers: _FakeContainers):
    return SimpleNamespace(
        from_env=lambda: SimpleNamespace(containers=containers)
    )


def test_restart_uses_labels_not_a_derived_name() -> None:
    api = _FakeContainer()
    containers = _FakeContainers([api])
    with patch.dict(
        "sys.modules", {"docker": _fake_docker(containers)}
    ):
        assert _restart_container("payment-service") is True
    assert api.restarted == 1
    assert containers.filters == {
        "label": [
            f"{RESTARTABLE_LABEL}=true",
            f"{SERVICE_LABEL}=payment-service",
        ]
    }


@pytest.mark.parametrize("service_name", ["postgres", "redis", "api", "worker"])
def test_infrastructure_names_never_reach_a_container(service_name: str) -> None:
    """A service called `postgres` must not find the database container."""
    containers = _FakeContainers([])
    with patch.dict("sys.modules", {"docker": _fake_docker(containers)}):
        assert _restart_container(service_name) is False
    assert containers.filters is not None
    # Only a label filter is ever sent — the name is not resolved as one.
    assert "name" not in containers.filters


def test_restart_refuses_when_more_than_one_container_matches() -> None:
    containers = _FakeContainers([_FakeContainer("a"), _FakeContainer("b")])
    with patch.dict("sys.modules", {"docker": _fake_docker(containers)}):
        assert _restart_container("api") is False


def test_restart_failure_is_returned_not_raised() -> None:
    def boom():
        raise RuntimeError("docker socket gone")

    fake = SimpleNamespace(from_env=boom)
    with patch.dict("sys.modules", {"docker": fake}):
        assert _restart_container("api") is False


def test_unknown_action_is_not_executed(db_session) -> None:
    row = _remediation(db_session, "self_destruct")
    assert execute_remediation(
        db_session, remediation=row, service_name="api"
    ) is False


@pytest.mark.parametrize("action_type", ["alert_escalation", "resource_scale_up"])
def test_operator_only_actions_are_not_recorded_as_executed(
    db_session, action_type: str
) -> None:
    """Gates passed, but these actions only log. Nothing ran."""
    row = _remediation(db_session, action_type)
    assert execute_remediation(
        db_session, remediation=row, service_name="api"
    ) is False
    assert row.executed is False


def test_failed_restart_is_not_recorded_as_executed(db_session) -> None:
    """052: a restart that did not run must not be stored as executed."""
    row = _remediation(db_session, "container_restart")
    with patch("app.healing.executor._restart_container", return_value=False):
        ok = execute_remediation(db_session, remediation=row, service_name="api")
    assert ok is False
    assert row.executed is False
