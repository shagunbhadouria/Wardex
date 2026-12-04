"""Detects missing trained-model artifacts so a worker without models is
loud at startup instead of silently scoring nothing (R-41, R-95)."""

from pathlib import Path

from app.anomaly_detection import model as anomaly_model
from app.deployment_risk import model as risk_model


def missing_model_artifacts() -> list[Path]:
    """Paths of expected model files that do not exist on disk.

    Module attributes are read at call time, not import time, so a changed
    MODEL_PATH is respected.
    """
    expected = [anomaly_model.MODEL_PATH, risk_model.MODEL_PATH]
    return [path for path in expected if not path.exists()]
