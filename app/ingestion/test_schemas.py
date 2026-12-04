"""Tests for app.ingestion.schemas (Rule R-44, R-45, R-31).

test_metric_snapshot_create_rejects_* below cover a real bug found
during Phase 6 error review, confirmed live before the fix existed:
standard JSON forbids Infinity/NaN literals, but Python's own json
module will emit and parse them, and Pydantic's bare `float` type
accepts them with no complaint. An Infinity value passed this schema
uncaught, was persisted to Postgres successfully, and then crashed the
real Celery anomaly-detection task with an unhandled
`ValueError: Input X contains infinity` from scikit-learn — after
exhausting all 3 retries, since the same bad value fails identically
every time. This is the exact failure mode R-31 exists to prevent:
validation belongs at the boundary, not discovered three retries deep
in a background worker.
"""

import math

import pytest
from pydantic import ValidationError

from app.ingestion.schemas import MetricSnapshotCreate


def test_metric_snapshot_create_accepts_normal_values() -> None:
    snapshot = MetricSnapshotCreate(
        cpu_percent=45.5,
        memory_percent=60.0,
        error_rate=0.5,
        api_latency_ms=120.0,
        request_count=500,
    )
    assert snapshot.cpu_percent == 45.5


@pytest.mark.parametrize(
    "field", ["cpu_percent", "memory_percent", "error_rate", "api_latency_ms"]
)
def test_metric_snapshot_create_rejects_infinity(field: str) -> None:
    base: dict[str, float] = {
        "cpu_percent": 50.0,
        "memory_percent": 50.0,
        "error_rate": 1.0,
        "api_latency_ms": 100.0,
    }
    base[field] = math.inf

    with pytest.raises(ValidationError):
        MetricSnapshotCreate(**base)


@pytest.mark.parametrize(
    "field", ["cpu_percent", "memory_percent", "error_rate", "api_latency_ms"]
)
def test_metric_snapshot_create_rejects_negative_infinity(field: str) -> None:
    base = {
        "cpu_percent": 50.0,
        "memory_percent": 50.0,
        "error_rate": 1.0,
        "api_latency_ms": 100.0,
    }
    base[field] = -math.inf

    with pytest.raises(ValidationError):
        MetricSnapshotCreate(**base)


@pytest.mark.parametrize(
    "field", ["cpu_percent", "memory_percent", "error_rate", "api_latency_ms"]
)
def test_metric_snapshot_create_rejects_nan(field: str) -> None:
    base = {
        "cpu_percent": 50.0,
        "memory_percent": 50.0,
        "error_rate": 1.0,
        "api_latency_ms": 100.0,
    }
    base[field] = math.nan

    with pytest.raises(ValidationError):
        MetricSnapshotCreate(**base)
