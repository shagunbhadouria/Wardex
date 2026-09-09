"""Tests for IncidentRepository (Rule R-44, R-17, R-45)."""

from sqlalchemy.orm import Session

from app.incident_analysis.models import Incident
from app.incident_analysis.repository import IncidentRepository
from app.services.repository import ServiceRepository


def test_list_all_filters_by_status_and_severity(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="incident-repo-test", environment="production"
    )
    db_session.add(Incident(service_id=svc.id, severity="high", status="open"))
    db_session.add(Incident(service_id=svc.id, severity="low", status="resolved"))
    db_session.commit()

    repo = IncidentRepository(db_session)
    results = repo.list_all(status="open", severity="high")

    assert len(results) == 1
    assert results[0].severity == "high"
    assert results[0].status == "open"


def test_get_by_id_returns_none_for_missing_incident(db_session: Session) -> None:
    import uuid

    repo = IncidentRepository(db_session)
    assert repo.get_by_id(uuid.uuid4()) is None


def test_get_by_id_returns_real_incident(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="incident-repo-get-test", environment="production"
    )
    incident = Incident(service_id=svc.id, severity="medium")
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)

    repo = IncidentRepository(db_session)
    fetched = repo.get_by_id(incident.id)

    assert fetched is not None
    assert fetched.id == incident.id
