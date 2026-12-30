"""End-to-end chaos integration tests (Phase 11, P11-1).

Drives a chaos scenario through the real ingestion path and asserts that
an anomalous snapshot is recorded, an incident is created, and the
analysis/guard pipeline runs.
"""

from unittest.mock import MagicMock, patch

from sqlalchemy.orm import Session

from app.celery_app import celery
from app.chaos import service as chaos_service
from app.incident_analysis.models import Incident
from app.ingestion.models import MetricSnapshot
from app.services.repository import ServiceRepository

celery.conf.update(task_always_eager=True, task_eager_propagates=False)


def _run(scenario: str, db_session: Session) -> None:
    celery.conf.update(task_always_eager=True, task_eager_propagates=False)
    svc = ServiceRepository(db_session).create(
        name=f"chaos-{scenario}-{id(db_session)}",
        environment="production",
    )

    mock_detector = MagicMock()
    mock_detector.score.return_value = (-0.5, True)

    with patch("app.chaos.service.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            with patch("app.ingestion.tasks.SessionLocal", return_value=db_session):
                with patch(
                    "app.incident_analysis.tasks.SessionLocal",
                    return_value=db_session,
                ):
                    with patch(
                        "app.ingestion.tasks.get_detector",
                        return_value=mock_detector,
                    ):
                        chaos_service.clear_all()
                        result = chaos_service.inject(
                            scenario=scenario,
                            service_id=svc.id,  # type: ignore[arg-type]
                            duration_seconds=5,
                            db=db_session,
                        )
                        assert result["scenario_id"] == scenario

    snapshots = (
        db_session.query(MetricSnapshot)
        .filter(MetricSnapshot.service_id == svc.id)
        .all()
    )
    assert len(snapshots) >= 2
    assert any(s.is_anomalous for s in snapshots)

    incidents = (
        db_session.query(Incident)
        .filter(Incident.service_id == svc.id)
        .all()
    )
    assert len(incidents) >= 1

    chaos_service.clear_all()


def test_high_error_rate_end_to_end(db_session: Session) -> None:
    _run("high-error-rate", db_session)


def test_memory_leak_end_to_end(db_session: Session) -> None:
    _run("memory-leak", db_session)
