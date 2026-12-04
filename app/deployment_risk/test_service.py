"""Tests for DeploymentService (business logic behind the webhook)."""

from unittest.mock import patch

import pytest
from sqlalchemy.orm import Session

from app.deployment_risk.service import DeploymentService
from app.services.models import Service
from app.shared.errors import NotFoundError, ValidationError

PUSH = {
    "head_commit": {"id": "a" * 40, "added": ["a.py"], "modified": ["b.py"]},
    "sender": {"login": "octocat"},
}


def _service(db: Session) -> Service:
    svc = Service(name="svc-deploy-test", environment="production")
    db.add(svc)
    db.flush()
    return svc


def test_record_push_persists_features_and_dispatches_scoring(
    db_session: Session,
) -> None:
    svc = _service(db_session)
    with patch("app.deployment_risk.service.score_deployment") as task:
        deployment = DeploymentService(db_session).record_push(svc.id, PUSH)
    assert deployment.files_changed == 2
    assert deployment.lines_changed == 70
    assert deployment.author_github == "octocat"
    assert 0 <= deployment.deploy_hour <= 23
    task.delay.assert_called_once_with(str(deployment.id))


def test_record_push_survives_broker_outage(db_session: Session) -> None:
    from kombu.exceptions import OperationalError

    svc = _service(db_session)
    with patch("app.deployment_risk.service.score_deployment") as task:
        task.delay.side_effect = OperationalError("broker down")
        deployment = DeploymentService(db_session).record_push(svc.id, PUSH)
    assert deployment.id is not None


def test_record_push_unknown_service_raises_not_found(db_session: Session) -> None:
    import uuid

    with patch("app.deployment_risk.service.score_deployment") as task:
        with pytest.raises(NotFoundError):
            DeploymentService(db_session).record_push(uuid.uuid4(), PUSH)
    task.delay.assert_not_called()


def test_record_push_invalid_payload_dispatches_nothing(db_session: Session) -> None:
    svc = _service(db_session)
    with patch("app.deployment_risk.service.score_deployment") as task:
        with pytest.raises(ValidationError):
            DeploymentService(db_session).record_push(svc.id, {"head_commit": None})
    task.delay.assert_not_called()
