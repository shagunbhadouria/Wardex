"""Tests for MetricSnapshotRepository (Rule R-44, R-17, R-45)."""

from sqlalchemy.orm import Session

from app.ingestion.repository import MetricSnapshotRepository
from app.services.repository import ServiceRepository


def test_create_and_list_for_service(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="ingestion-repo-test", environment="production"
    )
    repo = MetricSnapshotRepository(db_session)

    repo.create(
        service_id=svc.id,
        cpu_percent=50.0,
        memory_percent=60.0,
        error_rate=0.01,
        api_latency_ms=100.0,
    )
    repo.create(
        service_id=svc.id,
        cpu_percent=70.0,
        memory_percent=80.0,
        error_rate=0.02,
        api_latency_ms=150.0,
    )

    results = repo.list_for_service(svc.id)

    assert len(results) == 2
    assert results[0].recorded_at >= results[1].recorded_at  # newest first


def test_list_for_service_respects_limit(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="ingestion-repo-limit-test", environment="production"
    )
    repo = MetricSnapshotRepository(db_session)
    for _ in range(5):
        repo.create(
            service_id=svc.id,
            cpu_percent=1.0,
            memory_percent=1.0,
            error_rate=0.0,
            api_latency_ms=1.0,
        )

    results = repo.list_for_service(svc.id, limit=3)

    assert len(results) == 3


def test_get_by_id_returns_matching_snapshot(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="ingestion-repo-getbyid-test", environment="production"
    )
    repo = MetricSnapshotRepository(db_session)
    created = repo.create(
        service_id=svc.id,
        cpu_percent=42.0,
        memory_percent=55.0,
        error_rate=0.03,
        api_latency_ms=120.0,
    )

    found = repo.get_by_id(created.id)

    assert found is not None
    assert found.id == created.id


def test_get_by_id_returns_none_for_missing_snapshot(db_session: Session) -> None:
    repo = MetricSnapshotRepository(db_session)

    assert repo.get_by_id(999_999_999) is None


def test_update_anomaly_result_persists_score(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name="ingestion-repo-update-test", environment="production"
    )
    repo = MetricSnapshotRepository(db_session)
    created = repo.create(
        service_id=svc.id,
        cpu_percent=90.0,
        memory_percent=95.0,
        error_rate=0.5,
        api_latency_ms=800.0,
    )
    assert created.anomaly_score is None
    assert created.is_anomalous is False

    updated = repo.update_anomaly_result(
        created.id, anomaly_score=-0.42, is_anomalous=True
    )

    assert updated is not None
    assert updated.anomaly_score == -0.42
    assert updated.is_anomalous is True


def test_update_anomaly_result_returns_none_for_missing_snapshot(
    db_session: Session,
) -> None:
    repo = MetricSnapshotRepository(db_session)

    result = repo.update_anomaly_result(
        999_999_999, anomaly_score=-0.1, is_anomalous=False
    )

    assert result is None
