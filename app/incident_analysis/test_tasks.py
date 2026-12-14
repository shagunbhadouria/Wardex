"""Tests for incident tasks.py (Rule R-44, R-45, R-88)."""

import uuid
from unittest.mock import patch

from sqlalchemy.orm import Session

from app.celery_app import celery
from app.incident_analysis.models import Incident
from app.incident_analysis.tasks import run_incident_analysis
from app.services.repository import ServiceRepository

celery.conf.update(task_always_eager=True, task_eager_propagates=False)


def test_task_not_found(db_session: Session) -> None:
    with patch("app.incident_analysis.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            result = run_incident_analysis.run(str(uuid.uuid4()))
    assert result["status"] == "not_found"


def test_task_skips_resolved(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"t-{uuid.uuid4()}", environment="production"
    )
    incident = Incident(service_id=svc.id, severity="high", status="resolved")
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)

    with patch("app.incident_analysis.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            result = run_incident_analysis.run(str(incident.id))
    assert result["status"] == "already_resolved"


def test_task_idempotent_redelivery(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"t2-{uuid.uuid4()}", environment="production"
    )
    incident = Incident(
        service_id=svc.id,
        severity="high",
        status="open",
        anomaly_type="cpu_spike",
    )
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)

    with patch("app.incident_analysis.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            result = run_incident_analysis.run(str(incident.id))
    assert result["status"] == "diagnosed"
    # redeliver
    with patch("app.incident_analysis.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            result2 = run_incident_analysis.run(str(incident.id))
    assert result2["status"] == "diagnosed"
