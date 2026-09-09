"""Tests for the MetricSnapshot model (Rule R-44, R-17, R-45).

Requires services + metric_snapshots migrated — `alembic upgrade head`.
"""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ingestion.models import MetricSnapshot
from app.services.models import Service


def _make_service(db_session: Session, name: str = "metrics-test-service") -> Service:
    svc = Service(name=name)
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)
    return svc


def test_metric_snapshot_requires_a_real_service_id(db_session: Session) -> None:
    """FK constraint must actually be enforced by Postgres, not just assumed."""
    import uuid

    snapshot = MetricSnapshot(
        service_id=uuid.uuid4(),  # no matching service exists
        cpu_percent=50.0,
        memory_percent=60.0,
        error_rate=0.01,
        api_latency_ms=120.0,
    )
    db_session.add(snapshot)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_metric_snapshot_insert_and_defaults(db_session: Session) -> None:
    svc = _make_service(db_session)

    snapshot = MetricSnapshot(
        service_id=svc.id,
        cpu_percent=42.5,
        memory_percent=60.0,
        error_rate=0.01,
        api_latency_ms=120.0,
    )
    db_session.add(snapshot)
    db_session.commit()
    db_session.refresh(snapshot)

    assert snapshot.id is not None
    assert snapshot.request_count == 0
    assert snapshot.is_anomalous is False
    assert snapshot.anomaly_score is None
    assert snapshot.recorded_at is not None


def test_metric_snapshots_query_newest_first_by_service(db_session: Session) -> None:
    """Exercises the exact query pattern ix_..._service_id_recorded_at exists to serve.

    recorded_at is set explicitly here rather than left to its
    server_default=now(). Same root cause as documented in
    test_service_updated_at_changes_on_update: Postgres's NOW() is
    transaction-scoped, and db_session wraps the whole test in one
    transaction, so three inserts in a row would all get the identical
    timestamp — not because ordering is broken, but because there'd be
    nothing distinct to order by. This test's actual point is proving
    the ORDER BY ... DESC query pattern returns rows in the right
    sequence; giving each row a distinct, explicit timestamp tests that
    directly instead of depending on real wall-clock time advancing
    inside a single DB transaction.
    """
    from datetime import datetime, timedelta, timezone

    svc = _make_service(db_session, name="ordering-test-service")
    base_time = datetime.now(timezone.utc)

    for i, cpu_value in enumerate((10.0, 20.0, 30.0)):
        db_session.add(
            MetricSnapshot(
                service_id=svc.id,
                cpu_percent=cpu_value,
                memory_percent=1.0,
                error_rate=0.0,
                api_latency_ms=1.0,
                recorded_at=base_time + timedelta(seconds=i),
            )
        )
    db_session.commit()

    rows = (
        db_session.query(MetricSnapshot)
        .filter(MetricSnapshot.service_id == svc.id)
        .order_by(MetricSnapshot.recorded_at.desc())
        .all()
    )

    assert len(rows) == 3
    # Inserted in cpu order 10, 20, 30 with increasing timestamps —
    # newest-first must reverse that.
    assert [row.cpu_percent for row in rows] == [30.0, 20.0, 10.0]
