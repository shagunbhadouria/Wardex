"""Synthetic metric data generator for training/validating Isolation
Forest (Blueprint v2 Week 4: "Isolation Forest catches injected spike
in test").

There is no production traffic yet — this generates a plausible normal
operating distribution (steady CPU/memory/error-rate/latency with
realistic noise) plus a small number of deliberately injected spikes,
so the model has something to fit against and a labeled way to check
"did it actually catch the spike" before it ever sees a real metric.

This is explicitly a bootstrapping fixture, not a claim that synthetic
data is a permanent substitute for real traffic (same posture as
Blueprint v2's R-98 principle for synthetic training data generally —
documented transition plan, not indefinite synthetic-only training).
"""

import random
from dataclasses import dataclass


@dataclass
class SyntheticMetricPoint:
    cpu_percent: float
    memory_percent: float
    error_rate: float
    api_latency_ms: float
    request_count: int
    is_injected_anomaly: bool


def generate_normal_point(rng: random.Random) -> SyntheticMetricPoint:
    """One point drawn from a plausible steady-state service profile."""
    return SyntheticMetricPoint(
        cpu_percent=max(0.0, min(100.0, rng.gauss(35.0, 8.0))),
        memory_percent=max(0.0, min(100.0, rng.gauss(45.0, 10.0))),
        error_rate=max(0.0, rng.gauss(0.5, 0.3)),
        api_latency_ms=max(1.0, rng.gauss(120.0, 25.0)),
        request_count=max(0, int(rng.gauss(500, 100))),
        is_injected_anomaly=False,
    )


def generate_anomalous_point(rng: random.Random) -> SyntheticMetricPoint:
    """One point representing a real incident pattern: CPU/memory spike,
    elevated error rate, latency blowout — the "injected spike" the
    Week 4 milestone specifically asks the model to catch."""
    return SyntheticMetricPoint(
        cpu_percent=max(0.0, min(100.0, rng.gauss(92.0, 5.0))),
        memory_percent=max(0.0, min(100.0, rng.gauss(90.0, 6.0))),
        error_rate=max(0.0, rng.gauss(8.0, 2.5)),
        api_latency_ms=max(1.0, rng.gauss(1400.0, 300.0)),
        request_count=max(0, int(rng.gauss(150, 60))),
        is_injected_anomaly=True,
    )


def generate_dataset(
    n_normal: int = 2000,
    n_anomalous: int = 40,
    seed: int = 42,
) -> list[SyntheticMetricPoint]:
    """Generates a shuffled synthetic dataset: mostly normal points with
    a small injected-anomaly minority (~2% here, in line with the
    Blueprint's own "<8% false positive rate on real metric data"
    target implying anomalies are the rare case, not the common one).

    seed defaults fixed for reproducibility (R-103) — a training script
    invoked twice with the same seed produces the same dataset.
    """
    rng = random.Random(seed)
    points = [generate_normal_point(rng) for _ in range(n_normal)]
    points += [generate_anomalous_point(rng) for _ in range(n_anomalous)]
    rng.shuffle(points)
    return points
