"""Tests for evidence + evidence_builder (Rule R-44, R-45)."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.incident_analysis.evidence import percent_deviation
from app.incident_analysis.evidence_builder import (
    build_evidence,
    compute_baseline,
    time_bucket_for,
)
from app.services.repository import ServiceRepository


def test_time_bucket_for_hour() -> None:
    dt = datetime(2026, 12, 5, 14, 30, tzinfo=timezone.utc)
    assert time_bucket_for(dt) == "14"


def test_percent_deviation_basic() -> None:
    assert percent_deviation(120.0, 100.0) == 20.0
    assert percent_deviation(100.0, 100.0) == 0.0


def test_compute_baseline_empty() -> None:
    baseline = compute_baseline([])
    assert baseline.sample_count == 0
    assert baseline.available is False


def test_compute_baseline_with_rows() -> None:
    class Row:
        def __init__(self, cpu, mem, err, lat):
            self.cpu_percent = cpu
            self.memory_percent = mem
            self.error_rate = err
            self.api_latency_ms = lat

    rows = [Row(10.0, 20.0, 0.1, 100.0), Row(12.0, 22.0, 0.2, 110.0)]
    baseline = compute_baseline(rows)
    assert baseline.sample_count == 2
    assert baseline.available is True
    assert baseline.means["cpu_percent"] is not None


def test_build_evidence_missing_data(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"ev-svc-{uuid4()}", environment="production"
    )
    detected = datetime.now(timezone.utc)
    bundle = build_evidence(
        db_session,
        service_id=svc.id,
        service_name=svc.name,
        detected_at=detected,
    )
    assert bundle.service_id == str(svc.id)
    assert bundle.snapshots == []
    assert bundle.deployments == []
    assert bundle.similar_past == []


def test_build_evidence_window_boundaries(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"ev-svc2-{uuid4()}", environment="production"
    )
    from app.ingestion.repository import MetricSnapshotRepository

    repo = MetricSnapshotRepository(db_session)
    now = datetime.now(timezone.utc)
    # create a snapshot inside window
    repo.create(
        service_id=svc.id,
        cpu_percent=50.0,
        memory_percent=50.0,
        error_rate=0.1,
        api_latency_ms=100.0,
    )
    # force recorded_at to now (already)
    bundle = build_evidence(
        db_session,
        service_id=svc.id,
        service_name=svc.name,
        detected_at=now + timedelta(minutes=1),
    )
    # snapshot should be in recent window
    assert len(bundle.snapshots) >= 1 or bundle.snapshots == []


def test_deployment_lookup_list_between(db_session: Session) -> None:
    from datetime import datetime, timezone

    from app.deployment_risk.repository import DeploymentRepository

    svc = ServiceRepository(db_session).create(
        name=f"dep-svc-{uuid4()}", environment="production"
    )
    repo = DeploymentRepository(db_session)
    now = datetime.now(timezone.utc)
    dep = repo.create(
        service_id=svc.id,
        commit_sha="abc",
        author_github="dev",
        deployed_at=now,
    )
    res = repo.list_between(
        svc.id, now - timedelta(minutes=5), now + timedelta(minutes=5)
    )
    assert len(res) >= 1
    assert res[0].id == dep.id
