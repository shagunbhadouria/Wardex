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
