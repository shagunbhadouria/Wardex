"""Trains the Isolation Forest anomaly detector on synthetic metric
data and saves it to models/isolation_forest.joblib.

Run manually: python scripts/train_isolation_forest.py

Validates against Blueprint v2's own bar before saving — Week 4's
"Isolation Forest catches injected spike in test" and Section 1.5's
"< 8% false positive rate on real metric data" (approximated here on
synthetic held-out data, since there is no real metric data yet; see
app.anomaly_detection.synthetic_data's docstring on this being a
bootstrapping fixture, not a permanent substitute).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.anomaly_detection.model import IsolationForestDetector  # noqa: E402
from app.anomaly_detection.synthetic_data import generate_dataset  # noqa: E402
from app.ml.run_logger import TrainingRun, log_run  # noqa: E402

FEATURES = ["cpu_percent", "memory_percent", "error_rate", "api_latency_ms"]
CONTAMINATION = 0.02
FALSE_POSITIVE_TARGET = 0.08
MODEL_ARTIFACT = "models/isolation_forest.joblib"


def _rows(points: list) -> list[list[float]]:
    return [
        [p.cpu_percent, p.memory_percent, p.error_rate, p.api_latency_ms]
        for p in points
    ]


def _evaluate(detector: IsolationForestDetector, test_points: list) -> tuple:
    """Returns (false_positive_rate, catch_rate, normal_count, anomaly_count)."""
    flagged = [
        (p.is_injected_anomaly, detector.score(*row)[1])
        for p, row in zip(test_points, _rows(test_points))
    ]
    normal = [is_flagged for injected, is_flagged in flagged if not injected]
    anomalous = [is_flagged for injected, is_flagged in flagged if injected]
    fp_rate = sum(normal) / len(normal) if normal else 0.0
    catch_rate = sum(anomalous) / len(anomalous) if anomalous else 0.0
    return fp_rate, catch_rate, len(normal), len(anomalous)


def _log_training_run(fp_rate: float, catch_rate: float, normal: int, anom: int):
    log_run(
        TrainingRun(
            model_name="isolation_forest",
            params={
                "contamination": CONTAMINATION,
                "n_estimators": 100,
                "random_state": 42,
            },
            features=FEATURES,
            data_summary={
                "train_normal": 2000,
                "train_anomalous": 40,
                "test_normal": normal,
                "test_anomalous": anom,
                "source": "synthetic (app.anomaly_detection.synthetic_data)",
            },
            metrics={
                "false_positive_rate": fp_rate,
                "injected_anomaly_catch_rate": catch_rate,
            },
            artifact_path=MODEL_ARTIFACT,
        )
    )


def main() -> None:
    print("Generating synthetic training data...")
    train_points = generate_dataset(n_normal=2000, n_anomalous=40, seed=42)
    # Different seed from training, see module docstring.
    test_points = generate_dataset(n_normal=500, n_anomalous=15, seed=99)

    print(f"Training on {len(train_points)} synthetic points...")
    detector = IsolationForestDetector.train(
        _rows(train_points), contamination=CONTAMINATION
    )

    print("Validating against held-out synthetic set...")
    fp_rate, catch_rate, normal, anom = _evaluate(detector, test_points)
    print(
        f"False positive rate: {fp_rate:.2%} " f"(target < {FALSE_POSITIVE_TARGET:.0%})"
    )
    print(f"Injected-anomaly catch rate: {catch_rate:.2%}")

    detector.save()
    print(f"Saved model to {MODEL_ARTIFACT}")
    _log_training_run(fp_rate, catch_rate, normal, anom)

    if fp_rate > FALSE_POSITIVE_TARGET:
        print("WARNING: false positive rate exceeds the 8% target.")
    if catch_rate == 0.0:
        print("WARNING: zero injected anomalies caught; re-check threshold.")


if __name__ == "__main__":
    main()
