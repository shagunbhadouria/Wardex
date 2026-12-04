"""Tests for app.deployment_risk.tasks (Rule R-44, R-45, R-102).

Same mocking strategy as app.ingestion.test_tasks: get_scorer() is
mocked deterministically rather than relying on whether a trained
model artifact happens to exist on disk in a given environment. See
that file's docstring for the full reasoning — identical here, not
different reasoning that happens to look similar.
"""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import Session

from app.celery_app import celery
from app.deployment_risk.repository import DeploymentRepository
from app.deployment_risk.tasks import score_deployment
from app.services.repository import ServiceRepository

celery.conf.update(task_always_eager=True, task_eager_propagates=False)


def _make_deployment(db_session: Session):
    svc = ServiceRepository(db_session).create(
        name="deployment-task-test", environment="production"
    )
    repo = DeploymentRepository(db_session)
    return repo.create(
        service_id=svc.id,
        commit_sha="a" * 40,
        author_github="janedev",
        deployed_at=datetime.now(timezone.utc),
        lines_changed=200,
        files_changed=5,
        pr_review_count=1,
        deploy_hour=23,
        day_of_week=6,
        author_incident_rate=0.3,
    )


def test_score_deployment_scores_and_persists_with_loaded_model(
    db_session: Session,
) -> None:
    deployment = _make_deployment(db_session)

    mock_scorer = MagicMock()
    mock_scorer.score.return_value = (
        78.5,
        {"top_features": [{"feature": "lines_changed", "value": 200}]},
    )

    with patch("app.deployment_risk.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            with patch(
                "app.deployment_risk.tasks.get_scorer", return_value=mock_scorer
            ):
                result = score_deployment.run(str(deployment.id))

    assert result["status"] == "scored"
    assert result["risk_score"] == 78.5
    mock_scorer.score.assert_called_once_with([200.0, 5.0, 1.0, 23.0, 6.0, 0.3])

    repo = DeploymentRepository(db_session)
    updated = repo.get_by_id(deployment.id)
    assert updated is not None
    assert updated.risk_score == 78.5
    assert updated.risk_explanation == {
        "top_features": [{"feature": "lines_changed", "value": 200}]
    }


def test_score_deployment_handles_no_model_loaded(db_session: Session) -> None:
    deployment = _make_deployment(db_session)

    with patch("app.deployment_risk.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            with patch("app.deployment_risk.tasks.get_scorer", return_value=None):
                result = score_deployment.run(str(deployment.id))

    assert result["status"] == "no_model_loaded"

    repo = DeploymentRepository(db_session)
    updated = repo.get_by_id(deployment.id)
    assert updated is not None
    assert updated.risk_score is None


def test_score_deployment_handles_missing_deployment(db_session: Session) -> None:
    from uuid import uuid4

    missing_id = str(uuid4())

    with patch("app.deployment_risk.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            result = score_deployment.run(missing_id)

    assert result["status"] == "not_found"
    assert result["deployment_id"] == missing_id


def test_score_deployment_handles_null_feature_values_gracefully(
    db_session: Session,
) -> None:
    """A deployment row can exist with unset feature columns (nullable
    per Blueprint 2.3 — a row between webhook receipt and scoring).
    This test uses a deployment created WITHOUT the optional features
    to confirm the task doesn't crash on None values, treating them as
    0 rather than raising."""
    svc = ServiceRepository(db_session).create(
        name="deployment-task-null-features-test", environment="production"
    )
    repo = DeploymentRepository(db_session)
    deployment = repo.create(
        service_id=svc.id,
        commit_sha="b" * 40,
        author_github="janedev",
        deployed_at=datetime.now(timezone.utc),
        # lines_changed, files_changed, etc. all omitted -> None
    )

    mock_scorer = MagicMock()
    mock_scorer.score.return_value = (10.0, {"top_features": []})

    with patch("app.deployment_risk.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            with patch(
                "app.deployment_risk.tasks.get_scorer", return_value=mock_scorer
            ):
                result = score_deployment.run(str(deployment.id))

    assert result["status"] == "scored"
    mock_scorer.score.assert_called_once_with([0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
