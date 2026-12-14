"""Tests for perf metrics (Rule R-79 p95, R-87 memory)."""

from app.shared import perf_metrics as pm


def setup_function() -> None:
    pm.reset_for_tests()


def test_p95_empty_is_zero() -> None:
    assert pm.p95_latency("/nothing") == 0.0


def test_p95_of_known_values() -> None:
    for i in range(100):
        pm.record_latency("/test", float(i) / 1000.0)
    p95 = pm.p95_latency("/test")
    assert 0.09 <= p95 <= 0.10


def test_memory_baseline_positive() -> None:
    assert pm.memory_baseline_kb() > 0
    assert pm.current_memory_kb() > 0
