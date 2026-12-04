"""Isolation Forest anomaly detector (Blueprint v2 2.2: "Unsupervised —
no labeled anomaly data required. Interpretable score.").

Loaded once at startup via get_detector() (singleton, "Factory pattern
for model loading" per 3.2's allowed patterns) — never re-instantiated
per request or per Celery task, matching the ML-models dependency rule
in 3.2: "ML models — inference only, loaded once. No database access."

Threshold: uses the existing settings.ANOMALY_THRESHOLD (config.py,
predates this phase) against scikit-learn's decision_function output,
where more negative == more anomalous. That setting already existed
before Phase 6 touched anything, suggesting this threshold-based
design was anticipated rather than invented here.
"""

import threading
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from app.config import settings

MODEL_PATH = Path("models/isolation_forest.joblib")

FEATURE_NAMES = [
    "cpu_percent",
    "memory_percent",
    "error_rate",
    "api_latency_ms",
]


class IsolationForestDetector:
    """Thin wrapper around a trained sklearn IsolationForest.

    Deliberately does NOT touch the database (3.2's module dependency
    rule) — callers (app.ingestion.tasks) pass in the four feature
    values already read from a MetricSnapshot row; this class only
    does inference (or, via classmethod train(), offline training).
    """

    def __init__(self, model: IsolationForest) -> None:
        self._model = model

    @classmethod
    def train(
        cls,
        feature_rows: list[list[float]],
        *,
        contamination: float = 0.02,
        random_state: int = 42,
    ) -> "IsolationForestDetector":
        """Fits a new IsolationForest on feature rows ([cpu, memory,
        error_rate, latency] per row, matching FEATURE_NAMES order).

        contamination=0.02 matches synthetic_data.py's ~2% injected-
        anomaly rate — telling the model roughly what fraction of the
        training set is anomalous is how IsolationForest calibrates its
        decision boundary; this is a training-data-generation choice
        documented here, not an arbitrary default.
        """
        model = IsolationForest(
            contamination=contamination,
            random_state=random_state,
            n_estimators=100,
        )
        model.fit(np.array(feature_rows))
        return cls(model)

    def score(
        self,
        cpu_percent: float,
        memory_percent: float,
        error_rate: float,
        api_latency_ms: float,
    ) -> tuple[float, bool]:
        """Returns (anomaly_score, is_anomalous) for one metric point.

        anomaly_score is sklearn's decision_function output — negative
        values are more anomalous, positive are more normal (sklearn's
        own convention, not something this code invents). is_anomalous
        compares against settings.ANOMALY_THRESHOLD, so the threshold
        stays a config value (R-34: no magic numbers in business logic)
        rather than hardcoded here.
        """
        row = np.array([[cpu_percent, memory_percent, error_rate, api_latency_ms]])
        score = float(self._model.decision_function(row)[0])
        is_anomalous = score < settings.ANOMALY_THRESHOLD
        return score, is_anomalous

    def save(self, path: Path = MODEL_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self._model, path)

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> "IsolationForestDetector":
        model = joblib.load(path)
        return cls(model)


_detector: Optional[IsolationForestDetector] = None
_detector_lock = threading.Lock()


def get_detector() -> Optional[IsolationForestDetector]:
    """Returns the process-singleton detector, loading it from disk on
    first call. Returns None (not an exception) if no trained model
    artifact exists yet — callers (app.ingestion.tasks) must handle
    this honestly rather than assuming a model is always present; see
    that module's fallback behavior.

    Thread lock guards the lazy-load race (Celery worker with multiple
    threads/prefork children could otherwise load the model file
    redundantly, or interleave a partial load) — this is a plain
    double-checked lock, not premature optimization: model loading
    happens at most once per process, but that once must be safe.
    """
    global _detector
    if _detector is not None:
        return _detector
    with _detector_lock:
        if _detector is not None:
            return _detector
        if not MODEL_PATH.exists():
            return None
        _detector = IsolationForestDetector.load(MODEL_PATH)
        return _detector
