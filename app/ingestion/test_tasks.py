"""Tests for app.ingestion.tasks (Rule R-44, R-45, R-102).

Runs tasks synchronously via CELERY_TASK_ALWAYS_EAGER — Celery's
standard pattern for testing task logic without a running broker/
worker. Uses the real db_session fixture (conftest.py) rather than
mocking the DB, since these tasks ARE the DB-interaction logic; mocking
it away would leave nothing real under test (R-102: test what the
system does, not that something ran).

get_detector() IS mocked in both tests below — deliberately, not for
convenience. Whether models/isolation_forest.joblib exists on disk
during a given test run is environment-dependent (present after
scripts/train_isolation_forest.py has been run locally, absent on a
fresh CI checkout that hasn't run it), so a test that relied on the
real singleton would be nondeterministic across environments. Mocking
get_detector() lets this file assert BOTH real documented behaviors —
model loaded (real score) and no model loaded (honest None fallback)
— deterministically, matching R-102's "test what the system does when
X, when Y" standard rather than only ever exercising whichever branch
happens to be true in a given environment.
"""

from unittest.mock import MagicMock, patch

from sqlalchemy.orm import Session

from app.celery_app import celery
from app.ingestion.repository import MetricSnapshotRepository
from app.ingestion.tasks import run_anomaly_detection
from app.services.repository import ServiceRepository

celery.conf.update(task_always_eager=True, task_eager_propagates=False)


def _make_snapshot(db_session: Session):
    svc = ServiceRepository(db_session).create(
        name="ingestion-task-test", environment="production"
    )
    repo = MetricSnapshotRepository(db_session)
    return repo.create(
        service_id=svc.id,
        cpu_percent=91.0,
        memory_percent=88.0,
        error_rate=0.4,
        api_latency_ms=900.0,
    )


def test_run_anomaly_detection_scores_and_persists_with_loaded_model(
    db_session: Session,
) -> None:
    """Real behavior (Phase 6): with a trained model loaded, the task
    writes the model's actual anomaly_score/is_anomalous back to the
    row — not a stub value."""
    snapshot = _make_snapshot(db_session)

    mock_detector = MagicMock()
    mock_detector.score.return_value = (-0.35, True)

    # The task re-opens its own SessionLocal() rather than reusing the
    # test's db_session (see tasks.py docstring — Celery messages can't
    # carry a live session). Patch SessionLocal to hand back this same
    # transactional session so the task's writes are visible to the
    # test's assertions and get rolled back by the fixture afterward.
    with patch("app.ingestion.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            with patch("app.ingestion.tasks.get_detector", return_value=mock_detector):
                result = run_anomaly_detection.run(snapshot.id)

    assert result["status"] == "scored"
    assert result["is_anomalous"] is True
    mock_detector.score.assert_called_once_with(91.0, 88.0, 0.4, 900.0)

    repo = MetricSnapshotRepository(db_session)
    updated = repo.get_by_id(snapshot.id)
    assert updated is not None
    assert updated.is_anomalous is True
    assert updated.anomaly_score == -0.35


def test_run_anomaly_detection_falls_back_honestly_with_no_model_loaded(
    db_session: Session,
) -> None:
    """Real behavior: get_detector() returning None (no trained artifact
    on disk yet) does not crash the task — it scores as (None, False),
    the same honest 'no result' shape as Phase 5's original stub."""
    snapshot = _make_snapshot(db_session)

    with patch("app.ingestion.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            with patch("app.ingestion.tasks.get_detector", return_value=None):
                result = run_anomaly_detection.run(snapshot.id)

    assert result["status"] == "scored"
    assert result["is_anomalous"] is False

    repo = MetricSnapshotRepository(db_session)
    updated = repo.get_by_id(snapshot.id)
    assert updated is not None
    assert updated.is_anomalous is False
    assert updated.anomaly_score is None


def test_run_anomaly_detection_handles_missing_snapshot(db_session: Session) -> None:
    """Real behavior: a deleted/nonexistent snapshot_id doesn't crash the worker."""
    with patch("app.ingestion.tasks.SessionLocal", return_value=db_session):
        with patch.object(db_session, "close", lambda: None):
            result = run_anomaly_detection.run(999_999_999)

    assert result["status"] == "not_found"
    assert result["snapshot_id"] == 999_999_999
