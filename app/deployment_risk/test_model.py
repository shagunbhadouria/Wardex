"""Tests for the XGBoost deployment risk scorer.

Blueprint v2 Week 4 done-when: XGBoost > 78% accuracy on a held-out
synthetic test set. Asserted here, not only in the training script.
"""

from pathlib import Path

import pytest

from app.deployment_risk import model as model_module
from app.deployment_risk.model import DeploymentRiskScorer, get_scorer
from app.deployment_risk.synthetic_data import FEATURE_NAMES, generate_dataset


def _xy(data):
    return (
        [d.as_feature_row() for d in data],
        [1 if d.outcome == "incident" else 0 for d in data],
    )


@pytest.fixture(scope="module")
def scorer() -> DeploymentRiskScorer:
    x, y = _xy(generate_dataset(n=3000, seed=42))
    return DeploymentRiskScorer.train(x, y)


def test_accuracy_above_78_percent_on_held_out(scorer: DeploymentRiskScorer) -> None:
    x, y = _xy(generate_dataset(n=1000, seed=99))
    correct = sum(
        (scorer.score(row)[0] >= 50.0) == bool(label) for row, label in zip(x, y)
    )
    assert correct / len(y) > 0.78


def test_risky_deploy_scores_higher_than_safe_deploy(
    scorer: DeploymentRiskScorer,
) -> None:
    # lines, files, reviews, hour, day, author_incident_rate
    risky, _ = scorer.score([2500.0, 40.0, 0.0, 2.0, 4.0, 0.9])
    safe, _ = scorer.score([10.0, 1.0, 3.0, 11.0, 1.0, 0.0])
    assert risky > safe


def test_score_is_within_0_100(scorer: DeploymentRiskScorer) -> None:
    for row in ([0.0] * 6, [1e5, 500.0, 0.0, 23.0, 6.0, 1.0]):
        score, _ = scorer.score(row)
        assert 0.0 <= score <= 100.0


def test_explanation_has_top_3_known_features_with_instance_values(
    scorer: DeploymentRiskScorer,
) -> None:
    row = [300.0, 5.0, 1.0, 3.0, 4.0, 0.4]
    _, explanation = scorer.score(row)
    top = explanation["top_features"]
    assert len(top) == 3
    for item in top:
        assert item["feature"] in FEATURE_NAMES
        assert item["value"] == row[FEATURE_NAMES.index(item["feature"])]
    importances = [item["importance"] for item in top]
    assert importances == sorted(importances, reverse=True)


def test_save_and_load_roundtrip(scorer: DeploymentRiskScorer, tmp_path: Path) -> None:
    path = tmp_path / "xgb.joblib"
    scorer.save(path)
    loaded = DeploymentRiskScorer.load(path)
    row = [300.0, 5.0, 1.0, 3.0, 4.0, 0.4]
    assert loaded.score(row) == scorer.score(row)


def test_get_scorer_none_without_artifact(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(model_module, "_scorer", None)
    monkeypatch.setattr(model_module, "MODEL_PATH", tmp_path / "missing.joblib")
    assert get_scorer() is None


def test_get_scorer_loads_once_and_caches(
    scorer: DeploymentRiskScorer,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    path = tmp_path / "xgb.joblib"
    scorer.save(path)
    monkeypatch.setattr(model_module, "_scorer", None)
    monkeypatch.setattr(model_module, "MODEL_PATH", path)
    first = get_scorer()
    assert first is not None
    assert get_scorer() is first
