"""Tests for the deployment correlation written by resolve() (P8-5)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.deployment_risk.repository import DeploymentRepository
from app.incident_analysis.models import Incident
from app.incident_analysis.service import IncidentService
from app.incident_analysis.test_support import FakeLlm
from app.services.repository import ServiceRepository


def _incident(
    db_session: Session,
    *,
    supported_claims: list[dict],
    detected_at: datetime,
    remediation_success: bool | None = None,
) -> Incident:
    svc = ServiceRepository(db_session).create(
        name=f"resolve-outcome-{detected_at.timestamp()}",
        environment="production",
    )
    incident = Incident(
        service_id=svc.id,
        severity="high",
        anomaly_type="cpu_spike",
        detected_at=detected_at,
        status="diagnosed",
        root_cause="CPU spike",
        remediation_action="container_restart",
        remediation_success=remediation_success,
        supported_claims=supported_claims,
    )
    db_session.add(incident)
    db_session.flush()
    return incident


def _deployment(
    db_session: Session, incident: Incident, *, deployed_at: datetime
):
    return DeploymentRepository(db_session).create(
        service_id=incident.service_id,  # type: ignore[arg-type]
        commit_sha="a" * 40,
        author_github="devex",
        deployed_at=deployed_at,
    )


def _claim(deployment_id: str | None) -> dict:
    return {
        "claim_type": "recent_deployment",
        "statement": "A recent deployment may be related",
        "evidence_ids": [f"deployment:{deployment_id}"],
        "deployment_id": deployment_id,
    }


def _resolve(db_session: Session, incident: Incident) -> None:
    IncidentService(
        db_session, llm_client=FakeLlm(["postmortem text"])
    ).resolve(incident.id, None)


def test_resolve_links_named_deployment_as_incident_not_success(
    db_session: Session,
) -> None:
    now = datetime.now(timezone.utc)
    incident = _incident(
        db_session,
        supported_claims=[],
        detected_at=now,
        remediation_success=True,
    )
    deployment = _deployment(
        db_session, incident, deployed_at=now - timedelta(minutes=10)
    )
    incident.supported_claims = [_claim(str(deployment.id))]  # type: ignore[assignment]
    db_session.flush()

    _resolve(db_session, incident)
    db_session.refresh(deployment)

    assert deployment.outcome == "incident"
    assert deployment.incident_id == incident.id


def test_resolve_writes_nothing_without_a_named_claim(
    db_session: Session,
) -> None:
    now = datetime.now(timezone.utc)
    incident = _incident(
        db_session,
        supported_claims=[],
        detected_at=now,
        remediation_success=True,
    )
    deployment = _deployment(
        db_session, incident, deployed_at=now - timedelta(minutes=10)
    )

    _resolve(db_session, incident)
    db_session.refresh(deployment)

    assert deployment.outcome is None
    assert deployment.incident_id is None


def test_resolve_writes_nothing_when_deployment_is_outside_lookback(
    db_session: Session,
) -> None:
    now = datetime.now(timezone.utc)
    incident = _incident(db_session, supported_claims=[], detected_at=now)
    deployment = _deployment(
        db_session, incident, deployed_at=now - timedelta(hours=25)
    )
    incident.supported_claims = [_claim(str(deployment.id))]  # type: ignore[assignment]
    db_session.flush()

    _resolve(db_session, incident)
    db_session.refresh(deployment)

    assert deployment.outcome is None
    assert deployment.incident_id is None


def test_resolve_writes_nothing_when_claim_names_no_deployment(
    db_session: Session,
) -> None:
    now = datetime.now(timezone.utc)
    incident = _incident(db_session, supported_claims=[], detected_at=now)
    deployment = _deployment(
        db_session, incident, deployed_at=now - timedelta(minutes=10)
    )
    incident.supported_claims = [_claim(None)]  # type: ignore[assignment]
    db_session.flush()

    _resolve(db_session, incident)
    db_session.refresh(deployment)

    assert deployment.outcome is None
    assert deployment.incident_id is None
