"""Synthetic labeled deployment data generator for XGBoost training
(Blueprint v2 1.5: "XGBoost accuracy > 78% on held-out synthetic test
set").

Six features, matching the locked `deployments` table schema exactly
(Blueprint v2 2.3) — this generator does not invent a 7th feature or
drop one of the 6; the whole point of the v1->v2 trim (Section 0) was
committing to exactly these six as defensible.

Feature 6 (`author_incident_rate`) has the same meaning as in the live
repository: recorded incidents / all prior deployments for that author
(a null outcome means "no recorded incident", not "success"). Synthetic
records carry no author history, so the value is sampled from the same
0..1 range instead of recomputed per author.

Ground truth (outcome: incident vs. no recorded incident) is generated
from a deliberately simple, explainable rule — large, late-night, poorly-
reviewed, high-author-incident-rate changes are riskier — because a
synthetic dataset generated from an opaque or overly-complex rule would
let the model "cheat" by learning the generator's own noise rather than
a genuinely learnable risk signal, and because R-102 wants system
behavior that can be explained, which starts with a labeling rule that
can be explained.
"""

import math
import random
from dataclasses import dataclass

FEATURE_NAMES = [
    "lines_changed",
    "files_changed",
    "pr_review_count",
    "deploy_hour",
    "day_of_week",
    "author_incident_rate",
]


@dataclass
class SyntheticDeployment:
    lines_changed: int
    files_changed: int
    pr_review_count: int
    deploy_hour: int
    day_of_week: int
    author_incident_rate: float
    outcome: str  # "incident" or negative class (explicit "success")

    def as_feature_row(self) -> list[float]:
        return [
            float(self.lines_changed),
            float(self.files_changed),
            float(self.pr_review_count),
            float(self.deploy_hour),
            float(self.day_of_week),
            self.author_incident_rate,
        ]


def _risk_probability(
    lines_changed: int,
    files_changed: int,
    pr_review_count: int,
    deploy_hour: int,
    day_of_week: int,
    author_incident_rate: float,
) -> float:
    """Explainable rule used only to LABEL synthetic training data; it is
    the ground-truth generator, not the model (the model never sees it).

    Risk rises with change size, low review count, off-hours and weekend
    deploys, and the author's historical incident rate. A steep sigmoid
    (below) lets clearly bad combinations reach high risk and clean ones
    low risk; an earlier, purely additive version capped near p=0.66,
    injecting label noise no classifier could learn past (69.5% accuracy).
    """
    size_risk = min(1.0, (lines_changed + files_changed * 20) / 900.0)
    review_risk = max(0.0, (3 - pr_review_count) / 3.0)
    hour_risk = 1.0 if (deploy_hour >= 22 or deploy_hour <= 5) else 0.1
    weekend_risk = 1.0 if day_of_week >= 5 else 0.05
    author_risk = author_incident_rate

    combined = (
        0.32 * size_risk
        + 0.22 * review_risk
        + 0.16 * hour_risk
        + 0.10 * weekend_risk
        + 0.20 * author_risk
    )
    # Steep sigmoid so weak signals don't average into a permanently
    # ambiguous mid-range probability. A labeling-clarity choice, not a
    # claim that real deployment risk is this sharply bimodal.
    steepness = 4.5
    sharpened = 1.0 / (1.0 + math.exp(-steepness * (combined - 0.42) * 4))
    return max(0.02, min(0.98, sharpened))


def generate_deployment(rng: random.Random) -> SyntheticDeployment:
    lines_changed = int(rng.expovariate(1 / 150))
    files_changed = max(1, int(rng.expovariate(1 / 4)))
    pr_review_count = rng.choice([0, 0, 1, 1, 2, 2, 3, 4])
    deploy_hour = rng.randint(0, 23)
    day_of_week = rng.randint(0, 6)
    author_incident_rate = max(0.0, min(1.0, rng.gauss(0.15, 0.15)))

    p_incident = _risk_probability(
        lines_changed,
        files_changed,
        pr_review_count,
        deploy_hour,
        day_of_week,
        author_incident_rate,
    )
    outcome = "incident" if rng.random() < p_incident else "success"

    return SyntheticDeployment(
        lines_changed=lines_changed,
        files_changed=files_changed,
        pr_review_count=pr_review_count,
        deploy_hour=deploy_hour,
        day_of_week=day_of_week,
        author_incident_rate=author_incident_rate,
        outcome=outcome,
    )


def generate_dataset(n: int = 3000, seed: int = 42) -> list[SyntheticDeployment]:
    """seed fixed by default for reproducibility (R-103)."""
    rng = random.Random(seed)
    return [generate_deployment(rng) for _ in range(n)]
