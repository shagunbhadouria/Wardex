"""Flat JSON training run logger (Blueprint v2 1.2, 3.1).

Explicitly replaces MLflow — cut in the v1->v2 trim (Section 0:
"Redundant with Grafana for 'I track things I built.'"). Two models
trained a handful of times each during a solo portfolio build doesn't
need a tracking server; it needs every run's params and metrics
recorded somewhere durable and human-readable. A flat JSON Lines file
is that: one line per training run, append-only, diffable, and
grep-able without standing up any infrastructure.

R-103 ("MLflow or equivalent experiment tracking is set up before the
first model training run") is satisfied by this module, not by MLflow
itself — "or equivalent" is explicit in the rule's own title.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUN_LOG_PATH = Path("models/training_runs.jsonl")


@dataclass
class TrainingRun:
    """One row of the flat run log — everything R-103 asks to be
    reproducible about a training run: params, data version/size,
    feature set, and evaluation metrics."""

    model_name: str
    trained_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    params: dict[str, Any] = field(default_factory=dict)
    features: list[str] = field(default_factory=list)
    data_summary: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    artifact_path: str = ""


def log_run(run: TrainingRun, path: Path = RUN_LOG_PATH) -> None:
    """Appends one training run as a JSON line.

    Append-only by design (R-96's "log every single call" spirit
    applied to training runs, not just LLM calls) — a run log that
    could be edited in place isn't a reliable record of what actually
    happened during training.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(run.__dict__) + "\n")


def read_runs(model_name: str | None = None, path: Path = RUN_LOG_PATH) -> list[dict]:
    """Reads back logged runs, optionally filtered by model_name.

    Used by training scripts to report "the model that worked" against
    its own history (R-103's reproducibility bar) without needing a
    database or tracking server just to answer "what did the last run
    score."
    """
    if not path.exists():
        return []
    runs = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            run = json.loads(line)
            if model_name is None or run.get("model_name") == model_name:
                runs.append(run)
    return runs
