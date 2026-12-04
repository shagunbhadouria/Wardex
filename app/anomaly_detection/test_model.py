"""Tests for the Isolation Forest detector.

Blueprint v2 Week 4 done-when: "Isolation Forest catches injected spike
in test" and Section 1.5: false positive rate < 8%. Both asserted here
on a held-out seed, not only in the training script (R-44, R-66).
"""

from pathlib import Path

import pytest

from app.anomaly_detection import model as model_module
from app.anomaly_detection.model import IsolationForestDetector, get_detector
from app.anomaly_detection.synthetic_data import generate_dataset


def _rows(points) -> list[list[float]]:
    return [
        [p.cpu_percent, p.memory_percent, p.error_rate, p.api_latency_ms]
        for p in points
    ]


@pytest.fixture(scope="module")
def trained() -> IsolationForestDetector:
    train = generate_dataset(n_normal=2000, n_anomalous=40, seed=42)
    return IsolationForestDetector.train(_rows(train), contamination=0.02)


def test_catches_injected_spike(trained: IsolationForestDetector) -> None:
    score, is_anomalous = trained.score(95.0, 92.0, 9.0, 1500.0)
    assert is_anomalous is True
    assert score < 0


def test_normal_point_is_not_flagged(trained: IsolationForestDetector) -> None:
    score, is_anomalous = trained.score(35.0, 45.0, 0.5, 120.0)
    assert is_anomalous is False
    assert score > 0


def test_false_positive_rate_under_8_percent_on_held_out(
    trained: IsolationForestDetector,
) -> None:
    held_out = generate_dataset(n_normal=500, n_anomalous=15, seed=99)
    normal = [p for p in held_out if not p.is_injected_anomaly]
    false_positives = sum(
        trained.score(p.cpu_percent, p.memory_percent, p.error_rate, p.api_latency_ms)[
            1
        ]
        for p in normal
    )
    assert false_positives / len(normal) < 0.08


def test_catch_rate_on_held_out_anomalies(trained: IsolationForestDetector) -> None:
    held_out = generate_dataset(n_normal=500, n_anomalous=15, seed=99)
    anomalies = [p for p in held_out if p.is_injected_anomaly]
    caught = sum(
        trained.score(p.cpu_percent, p.memory_percent, p.error_rate, p.api_latency_ms)[
            1
        ]
        for p in anomalies
    )
    assert caught / len(anomalies) >= 0.9


def test_threshold_comes_from_settings(
    trained: IsolationForestDetector, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model_module.settings, "ANOMALY_THRESHOLD", 10.0)
    _, is_anomalous = trained.score(35.0, 45.0, 0.5, 120.0)
    assert is_anomalous is True


def test_save_and_load_roundtrip(
    trained: IsolationForestDetector, tmp_path: Path
) -> None:
    path = tmp_path / "if.joblib"
    trained.save(path)
    loaded = IsolationForestDetector.load(path)
    args = (95.0, 92.0, 9.0, 1500.0)
    assert loaded.score(*args) == trained.score(*args)


def test_get_detector_returns_none_without_artifact(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(model_module, "_detector", None)
    monkeypatch.setattr(model_module, "MODEL_PATH", tmp_path / "missing.joblib")
    assert get_detector() is None


def test_get_detector_loads_once_and_caches(
    trained: IsolationForestDetector,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    path = tmp_path / "if.joblib"
    trained.save(path)
    monkeypatch.setattr(model_module, "_detector", None)
    monkeypatch.setattr(model_module, "MODEL_PATH", path)
    first = get_detector()
    assert first is not None
    assert get_detector() is first
