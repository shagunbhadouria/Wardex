"""Range validation tests for MetricSnapshotCreate (BUG-008/009/010)."""

import pytest
from pydantic import ValidationError

from app.ingestion.schemas import (
    API_LATENCY_MS_MAX,
    POSTGRES_INT_MAX,
    MetricSnapshotCreate,
)

VALID = {
    "cpu_percent": 35,
    "memory_percent": 50,
    "error_rate": 0.1,
    "api_latency_ms": 120,
    "request_count": 200,
}


def make(**overrides):
    return MetricSnapshotCreate(**{**VALID, **overrides})


def test_valid_payload_accepted():
    assert make().cpu_percent == 35


def test_boundary_values_accepted():
    m = make(cpu_percent=0, memory_percent=100, error_rate=0,
             api_latency_ms=0, request_count=0)
    assert m.memory_percent == 100


@pytest.mark.parametrize("field", ["cpu_percent", "memory_percent"])
@pytest.mark.parametrize("bad", [-5, -0.01, 100.01, 150])
def test_percent_out_of_range_rejected(field, bad):
    with pytest.raises(ValidationError):
        make(**{field: bad})


@pytest.mark.parametrize("bad", [-1, 1e308])
def test_api_latency_out_of_range_rejected(bad):
    with pytest.raises(ValidationError):
        make(api_latency_ms=bad)


def test_api_latency_at_max_accepted():
    assert make(api_latency_ms=API_LATENCY_MS_MAX)


@pytest.mark.parametrize("bad", [-1, POSTGRES_INT_MAX + 1])
def test_request_count_out_of_range_rejected(bad):
    with pytest.raises(ValidationError):
        make(request_count=bad)


def test_negative_error_rate_rejected():
    with pytest.raises(ValidationError):
        make(error_rate=-0.5)


@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan")])
def test_non_finite_still_rejected(bad):
    with pytest.raises(ValidationError):
        make(cpu_percent=bad)
