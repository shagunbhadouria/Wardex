"""Tests for the synthetic metric generator (reproducibility, R-103)."""

from app.anomaly_detection.synthetic_data import generate_dataset


def test_dataset_has_requested_counts() -> None:
    points = generate_dataset(n_normal=100, n_anomalous=5, seed=1)
    assert len(points) == 105
    assert sum(p.is_injected_anomaly for p in points) == 5


def test_same_seed_is_reproducible() -> None:
    a = generate_dataset(n_normal=50, n_anomalous=2, seed=7)
    b = generate_dataset(n_normal=50, n_anomalous=2, seed=7)
    assert a == b


def test_different_seed_differs() -> None:
    a = generate_dataset(n_normal=50, n_anomalous=2, seed=7)
    b = generate_dataset(n_normal=50, n_anomalous=2, seed=8)
    assert a != b


def test_values_stay_in_valid_ranges() -> None:
    for p in generate_dataset(n_normal=300, n_anomalous=30, seed=3):
        assert 0.0 <= p.cpu_percent <= 100.0
        assert 0.0 <= p.memory_percent <= 100.0
        assert p.error_rate >= 0.0
        assert p.api_latency_ms >= 1.0
        assert p.request_count >= 0


def test_anomalous_points_are_more_extreme_on_average() -> None:
    points = generate_dataset(n_normal=500, n_anomalous=50, seed=5)
    normal = [p for p in points if not p.is_injected_anomaly]
    anomalous = [p for p in points if p.is_injected_anomaly]
    assert sum(p.cpu_percent for p in anomalous) / len(anomalous) > sum(
        p.cpu_percent for p in normal
    ) / len(normal)
