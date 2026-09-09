"""Tests for DeploymentRepository (Rule R-44, R-17, R-45)."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.deployment_risk.models import Deployment
from app.deployment_risk.repository import DeploymentRepository
from app.services.repository import ServiceRepository


def test_list_all_filters_by_service_id(db_session: Session) -> None:
    svc_a = ServiceRepository(db_session).create(
        name="deploy-repo-test-a", environment="production"
    )
    svc_b = ServiceRepository(db_session).create(
        name="deploy-repo-test-b", environment="production"
    )
    db_session.add(
        Deployment(
            service_id=svc_a.id,
            commit_sha="a" * 40,
            author_github="octocat",
            deployed_at=datetime.now(timezone.utc),
        )
    )
    db_session.add(
        Deployment(
            service_id=svc_b.id,
            commit_sha="b" * 40,
            author_github="octocat",
            deployed_at=datetime.now(timezone.utc),
        )
    )
    db_session.commit()

    repo = DeploymentRepository(db_session)
    results = repo.list_all(service_id=svc_a.id)

    assert len(results) == 1
    assert results[0].service_id == svc_a.id


def test_list_all_with_no_filter_returns_all(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="deploy-repo-test-all", environment="production"
    )
    db_session.add(
        Deployment(
            service_id=svc.id,
            commit_sha="c" * 40,
            author_github="octocat",
            deployed_at=datetime.now(timezone.utc),
        )
    )
    db_session.commit()

    repo = DeploymentRepository(db_session)
    results = repo.list_all()

    assert any(d.service_id == svc.id for d in results)
