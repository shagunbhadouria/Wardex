"""XGBoost deployment risk classifier (Blueprint v2 2.2: "Native
missing-feature handling, built-in feature importance, fast
inference").

Same singleton/factory loading pattern as
app.anomaly_detection.model.IsolationForestDetector — one process-wide
instance, loaded once, inference-only (3.2's ML-models dependency
rule: no database access from this module).
"""

import threading
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
import xgboost as xgb

from app.deployment_risk.synthetic_data import FEATURE_NAMES

MODEL_PATH = Path("models/xgboost_deployment_risk.joblib")


class DeploymentRiskScorer:
    """Thin wrapper around a trained XGBoost classifier.

    Outputs a 0-100 risk_score (Blueprint v2 2.3: "XGBoost output,
    0-100") derived from predict_proba's incident-class probability,
    and a risk_explanation naming the model's top 3 global feature
    importances (matches the `risk_explanation JSONB` column's documented
    purpose: "Top 3 contributing features"), each paired with this
    deployment's feature value. They are not local per-deployment
    contributions.
    """

    def __init__(self, model: xgb.XGBClassifier) -> None:
        self._model = model

    @classmethod
    def train(
        cls,
        feature_rows: list[list[float]],
        labels: list[int],
        *,
        random_state: int = 42,
    ) -> "DeploymentRiskScorer":
        """labels: 1 = recorded incident, 0 = no recorded incident.
        Binary classification matching the Blueprint's "0-100 score"
        framing as a calibrated probability of a bad outcome. A null
        outcome means "no recorded incident", not "success"; the
        negative class covers both. Not a multi-class rollback/incident/
        success distinction (outcome tracking for rollback is a separate
        DB column, not something this model predicts)."""
        model = xgb.XGBClassifier(
            n_estimators=100,
            max_depth=4,
            learning_rate=0.1,
            random_state=random_state,
            eval_metric="logloss",
        )
        model.fit(np.array(feature_rows), np.array(labels))
        return cls(model)

    def score(self, feature_row: list[float]) -> tuple[float, dict]:
        """Returns (risk_score 0-100, risk_explanation dict).

        risk_explanation lists the top 3 features by this model's global
        gain-based `feature_importances_`. The ranking is the same for
        every deployment; only each feature's `value` is specific to this
        deployment. These are global model importances, not this
        deployment's own contribution to its score.
        """
        row = np.array([feature_row])
        probability_incident = float(self._model.predict_proba(row)[0][1])
        risk_score = round(probability_incident * 100, 2)

        importances = self._model.feature_importances_
        ranked = sorted(
            zip(FEATURE_NAMES, importances, feature_row),
            key=lambda t: t[1],
            reverse=True,
        )[:3]
        risk_explanation = {
            "top_features": [
                {
                    "feature": name,
                    "importance": round(float(importance), 4),
                    "value": value,
                }
                for name, importance, value in ranked
            ]
        }
        return risk_score, risk_explanation

    def save(self, path: Path = MODEL_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self._model, path)

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> "DeploymentRiskScorer":
        model = joblib.load(path)
        return cls(model)


_scorer: Optional[DeploymentRiskScorer] = None
_scorer_lock = threading.Lock()


def get_scorer() -> Optional[DeploymentRiskScorer]:
    """Returns the process-singleton scorer, loading it from disk on
    first call. Returns None if no trained artifact exists yet — same
    honest-absence contract as anomaly_detection.model.get_detector();
    see that module's docstring for the double-checked-lock rationale,
    identical here.
    """
    global _scorer
    if _scorer is not None:
        return _scorer
    with _scorer_lock:
        if _scorer is not None:
            return _scorer
        if not MODEL_PATH.exists():
            return None
        _scorer = DeploymentRiskScorer.load(MODEL_PATH)
        return _scorer
