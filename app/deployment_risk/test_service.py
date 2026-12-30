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


def test_record_push_computes_rate_from_prior_deployments_only(
    db_session: Session,
) -> None:
    """1 incident among 10 prior deployments is 0.1; null outcomes count."""
    from datetime import datetime, timezone
    from uuid import uuid4

    from app.deployment_risk.repository import DeploymentRepository

    svc = _service(db_session)
    author = f"push-rate-author-{uuid4()}"
    repo = DeploymentRepository(db_session)
    for i in range(10):
        d = repo.create(
            service_id=svc.id,
            commit_sha=str(i) * 40,
            author_github=author,
            deployed_at=datetime.now(timezone.utc),
        )
        if i == 0:
            d.outcome = "incident"  # type: ignore[assignment]  # TYPE-002
    db_session.commit()

    payload = {
        "head_commit": {
            "id": "f" * 40,
            "added": ["a.py"],
            "modified": ["b.py"],
        },
        "sender": {"login": author},
    }
    with patch("app.deployment_risk.service.score_deployment") as task:
        deployment = DeploymentService(db_session).record_push(svc.id, payload)

    assert deployment.author_incident_rate == 0.1
    task.delay.assert_called_once_with(str(deployment.id))
