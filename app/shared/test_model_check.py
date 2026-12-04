"""Tests for the missing-model startup check."""

from pathlib import Path

import pytest

from app.anomaly_detection import model as anomaly_model
from app.deployment_risk import model as risk_model
from app.shared.model_check import missing_model_artifacts


def test_reports_both_missing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(anomaly_model, "MODEL_PATH", tmp_path / "a.joblib")
    monkeypatch.setattr(risk_model, "MODEL_PATH", tmp_path / "b.joblib")
    assert missing_model_artifacts() == [tmp_path / "a.joblib", tmp_path / "b.joblib"]


def test_reports_only_the_missing_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    present = tmp_path / "a.joblib"
    present.write_bytes(b"x")
    monkeypatch.setattr(anomaly_model, "MODEL_PATH", present)
    monkeypatch.setattr(risk_model, "MODEL_PATH", tmp_path / "b.joblib")
    assert missing_model_artifacts() == [tmp_path / "b.joblib"]


def test_reports_nothing_when_all_present(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name, module in (("a", anomaly_model), ("b", risk_model)):
        path = tmp_path / f"{name}.joblib"
        path.write_bytes(b"x")
        monkeypatch.setattr(module, "MODEL_PATH", path)
    assert missing_model_artifacts() == []
