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


def test_create_persists_a_deployment(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="deploy-repo-create-test", environment="production"
    )
    repo = DeploymentRepository(db_session)

    deployment = repo.create(
        service_id=svc.id,
        commit_sha="c" * 40,
        author_github="janedev",
        deployed_at=datetime.now(timezone.utc),
        lines_changed=120,
        files_changed=4,
        pr_review_count=2,
        deploy_hour=14,
        day_of_week=2,
        author_incident_rate=0.1,
    )

    assert deployment.id is not None
    assert deployment.commit_sha == "c" * 40
    assert deployment.risk_score is None


def test_get_by_id_returns_matching_deployment(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="deploy-repo-getbyid-test", environment="production"
    )
    repo = DeploymentRepository(db_session)
    created = repo.create(
        service_id=svc.id,
        commit_sha="d" * 40,
        author_github="janedev",
        deployed_at=datetime.now(timezone.utc),
    )

    found = repo.get_by_id(created.id)

    assert found is not None
    assert found.id == created.id


def test_get_by_id_returns_none_for_missing_deployment(db_session: Session) -> None:
    from uuid import uuid4

    repo = DeploymentRepository(db_session)

    assert repo.get_by_id(uuid4()) is None


def test_update_risk_result_persists_score_and_explanation(
    db_session: Session,
) -> None:
    svc = ServiceRepository(db_session).create(
        name="deploy-repo-update-test", environment="production"
    )
    repo = DeploymentRepository(db_session)
    created = repo.create(
        service_id=svc.id,
        commit_sha="e" * 40,
        author_github="janedev",
        deployed_at=datetime.now(timezone.utc),
    )
    assert created.risk_score is None

    updated = repo.update_risk_result(
        created.id,
        risk_score=72.5,
        risk_explanation={"top_features": [{"feature": "lines_changed", "value": 500}]},
    )

    assert updated is not None
    assert updated.risk_score == 72.5
    assert updated.risk_explanation == {
        "top_features": [{"feature": "lines_changed", "value": 500}]
    }


def test_update_risk_result_returns_none_for_missing_deployment(
    db_session: Session,
) -> None:
    from uuid import uuid4

    repo = DeploymentRepository(db_session)

    result = repo.update_risk_result(uuid4(), risk_score=10.0, risk_explanation={})

    assert result is None


def test_author_incident_rate_returns_zero_for_unknown_author(
    db_session: Session,
) -> None:
    repo = DeploymentRepository(db_session)

    assert repo.author_incident_rate("nobody_has_deployed_before") == 0.0


def test_author_incident_rate_one_incident_among_ten_prior_deployments(
    db_session: Session,
) -> None:
    """1 incident among 10 prior deployments is 0.1, not 1.0.

    Null outcome means no recorded incident. It still counts in the
    denominator (all prior deployments), and nothing writes to it.
    """
    from uuid import uuid4

    svc = ServiceRepository(db_session).create(
        name=f"deploy-repo-rate-ten-{uuid4()}", environment="production"
    )
    repo = DeploymentRepository(db_session)
    author = f"ten-deploy-author-{uuid4()}"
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
    current = repo.create(
        service_id=svc.id,
        commit_sha="z" * 40,
        author_github=author,
        deployed_at=datetime.now(timezone.utc),
    )
    current.outcome = "incident"  # type: ignore[assignment]  # TYPE-002
    db_session.commit()

    rate = repo.author_incident_rate(
        author, exclude_deployment_id=current.id
    )

    assert rate == 0.1


def test_author_incident_rate_computes_ratio_from_history(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="deploy-repo-rate-test", environment="production"
    )
    repo = DeploymentRepository(db_session)

    # 1 incident among 5 prior deployments = 20%. All prior deployments
    # count in the denominator, including the one with a null outcome. A
    # null outcome means "no recorded incident", not "success".
    for i, outcome in enumerate(["success", "success", "success", "incident"]):
        d = repo.create(
            service_id=svc.id,
            commit_sha=str(i) * 40,
            author_github="rate-test-author",
            deployed_at=datetime.now(timezone.utc),
        )
        d.outcome = outcome  # type: ignore[assignment]  # TYPE-002
    db_session.commit()

    # Deployment with a null outcome still counts in the denominator.
    null_outcome = repo.create(
        service_id=svc.id,
        commit_sha="f" * 40,
        author_github="rate-test-author",
        deployed_at=datetime.now(timezone.utc),
    )

    rate = repo.author_incident_rate("rate-test-author")

    assert rate == 0.2
    db_session.refresh(null_outcome)
    assert null_outcome.outcome is None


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


def test_update_outcome_writes_outcome_and_incident(
    db_session: Session,
) -> None:
    svc = ServiceRepository(db_session).create(
        name="outcome-write-test", environment="production"
    )
    from app.incident_analysis.models import Incident

    incident = Incident(service_id=svc.id, severity="high")
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)
    repo = DeploymentRepository(db_session)
    deployment = repo.create(
        service_id=svc.id,
        commit_sha="1" * 40,
        author_github="octocat",
        deployed_at=datetime.now(timezone.utc),
    )
    updated = repo.update_outcome(
        deployment.id, outcome="incident", incident_id=incident.id
    )
    assert updated is not None
    assert updated.outcome == "incident"
    assert updated.incident_id == incident.id


def test_link_incident_to_outcome_marks_only_a_named_deployment(
    db_session: Session,
) -> None:
    svc = ServiceRepository(db_session).create(
        name="outcome-link-test", environment="production"
    )
    from app.incident_analysis.models import Incident

    now = datetime.now(timezone.utc)
    incident = Incident(service_id=svc.id, severity="high", detected_at=now)
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)
    repo = DeploymentRepository(db_session)
    deployment = repo.create(
        service_id=svc.id,
        commit_sha="2" * 40,
        author_github="octocat",
        deployed_at=now,
    )
    linked = repo.link_incident_to_outcome(
        service_id=svc.id,
        detected_at=now,
        incident_id=incident.id,
        outcome="incident",
        deployment_id=str(deployment.id),
    )
    assert linked is not None
    assert linked.id == deployment.id
    assert linked.outcome == "incident"
    assert linked.incident_id == incident.id


def test_link_incident_to_outcome_writes_nothing_without_a_named_deploy(
    db_session: Session,
) -> None:
    """P8-5: an unrelated recent deployment is never blamed."""
    from app.incident_analysis.models import Incident

    svc = ServiceRepository(db_session).create(
        name="outcome-no-link-test", environment="production"
    )
    now = datetime.now(timezone.utc)
    incident = Incident(service_id=svc.id, severity="high", detected_at=now)
    db_session.add(incident)
    db_session.commit()
    repo = DeploymentRepository(db_session)
    deployment = repo.create(
        service_id=svc.id,
        commit_sha="3" * 40,
        author_github="octocat",
        deployed_at=now,
    )
    assert (
        repo.link_incident_to_outcome(
            service_id=svc.id,
            detected_at=now,
            incident_id=incident.id,
            outcome="incident",
            deployment_id=None,
        )
        is None
    )
    db_session.refresh(deployment)
    assert deployment.outcome is None
    assert deployment.incident_id is None
