"""Evidence data model for incident analysis (Phase 7, 5.3).

This module defines WHAT evidence looks like. Building it from stored rows
lives in app.incident_analysis.evidence_builder, and the deterministic
classification rules live there too — split to keep every file under the
300-line limit (R-16) without merging unrelated concerns.

What counts as "evidence" in this project (prompt 4): metric_snapshots,
deployments and past resolved incidents. There is no log ingestion and no
log table, so no log evidence is fabricated here (Blueprint deviation 2).
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

#: The four metric columns a claim may reference (Blueprint v2 2.3).
METRIC_NAMES: tuple[str, ...] = (
    "cpu_percent",
    "memory_percent",
    "error_rate",
    "api_latency_ms",
)

#: One canonical evidence-id format, defined once (R-34, P7-1):
#: `kind:value`, NO space after the colon. The analysis prompt's sample
#: answer cites `metric:1`, and the Guard compares these strings exactly,
#: so any other shape (for example `metric: 1`) makes a model that copies
#: the prompt look like it invented evidence.
EVIDENCE_ID_SEPARATOR = ":"
METRIC_EVIDENCE_KIND = "metric"
DEPLOYMENT_EVIDENCE_KIND = "deployment"
INCIDENT_EVIDENCE_KIND = "incident"
BASELINE_EVIDENCE_KIND = "baseline"


def evidence_id(kind: str, value: object) -> str:
    """Builds a citable id in the one canonical format."""
    return f"{kind}{EVIDENCE_ID_SEPARATOR}{value}"


#: Below this, a baseline mean is treated as "effectively zero" so
#: percentage deviation doesn't divide by ~0.
_NEAR_ZERO = 1e-9


def as_utc(value: datetime) -> datetime:
    """Normalizes to an aware UTC datetime so comparisons never raise.

    Postgres returns tz-aware values for TIMESTAMPTZ, but a value
    constructed in a test (or a future caller) may be naive; treating
    naive input as UTC is the honest reading for a UTC-only schema
    (Blueprint 2.3: every timestamp is TIMESTAMPTZ).
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def percent_deviation(value: float, mean: Optional[float]) -> float:
    """Percent deviation of `value` from `mean`, signed.

    A mean that is effectively zero yields 0.0 when the value is also
    ~zero, otherwise a signed 100% (a metric appearing from nothing is a
    real deviation; reporting infinity would make the JSON prompt
    unparseable and the threshold check meaningless).
    """
    if mean is None:
        return 0.0
    if abs(mean) < _NEAR_ZERO:
        if abs(value) < _NEAR_ZERO:
            return 0.0
        return 100.0 if value > 0 else -100.0
    return round((value - mean) / abs(mean) * 100.0, 2)


@dataclass(frozen=True)
class Baseline:
    """Mean/std of each metric over the pre-anomaly window.

    Population standard deviation, not sample: the window is the whole
    population being described, and `statistics.pstdev` is defined for a
    single sample where `stdev` is not. A window with zero usable samples
    is represented by means=None rather than a fabricated zero baseline —
    the Guard then rejects metric claims, which is the truthful outcome.
    """

    means: dict[str, Optional[float]] = field(default_factory=dict)
    stds: dict[str, float] = field(default_factory=dict)
    sample_count: int = 0

    @property
    def available(self) -> bool:
        return self.sample_count > 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "mean": self.means,
            "std": self.stds,
            "sample_count": self.sample_count,
        }


@dataclass(frozen=True)
class MetricEvidence:
    """One metric snapshot, with its deviation from the baseline."""

    snapshot_id: int
    recorded_at: datetime
    values: dict[str, float]
    is_anomalous: bool
    anomaly_score: Optional[float]
    deviations_pct: dict[str, float]

    @property
    def evidence_id(self) -> str:
        return evidence_id(METRIC_EVIDENCE_KIND, self.snapshot_id)

    def as_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "recorded_at": self.recorded_at.isoformat(),
            "values": self.values,
            "deviation_pct": self.deviations_pct,
            "is_anomalous": self.is_anomalous,
            "anomaly_score": self.anomaly_score,
        }


@dataclass(frozen=True)
class DeploymentEvidence:
    """A deployment inside the lookback window."""

    deployment_id: str
    commit_sha: str
    author_github: str
    deployed_at: datetime
    risk_score: Optional[float]
    outcome: Optional[str]

    @property
    def evidence_id(self) -> str:
        return evidence_id(DEPLOYMENT_EVIDENCE_KIND, self.deployment_id)

    def as_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "commit_sha": self.commit_sha,
            "author_github": self.author_github,
            "deployed_at": self.deployed_at.isoformat(),
            "risk_score": self.risk_score,
            "outcome": self.outcome,
        }


@dataclass(frozen=True)
class PastIncidentEvidence:
    """A resolved incident matching this one's fingerprint."""

    incident_id: str
    anomaly_type: Optional[str]
    severity: str
    root_cause: Optional[str]
    resolved_at: Optional[datetime]

    @property
    def evidence_id(self) -> str:
        return evidence_id(INCIDENT_EVIDENCE_KIND, self.incident_id)

    def as_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "anomaly_type": self.anomaly_type,
            "severity": self.severity,
            "root_cause": self.root_cause,
            "resolved_at": (self.resolved_at.isoformat() if self.resolved_at else None),
        }


@dataclass(frozen=True)
class EvidenceBundle:
    """Everything the pipeline may reason about for one incident."""

    service_id: str
    service_name: str
    detected_at: datetime
    time_bucket: str
    baseline: Baseline
    snapshots: list[MetricEvidence]
    deployments: list[DeploymentEvidence]
    similar_past: list[PastIncidentEvidence]
    incident_id: Optional[str] = None

    def evidence_ids(self) -> set[str]:
        """Every citable id. Claims citing anything else are rejected."""
        ids = {
            evidence_id(BASELINE_EVIDENCE_KIND, metric) for metric in METRIC_NAMES
        }
        ids.update(s.evidence_id for s in self.snapshots)
        ids.update(d.evidence_id for d in self.deployments)
        ids.update(p.evidence_id for p in self.similar_past)
        return ids

    def latest_snapshot(self) -> Optional[MetricEvidence]:
        if not self.snapshots:
            return None
        return max(self.snapshots, key=lambda s: s.recorded_at)

    def snapshot_by_id(self, evidence_id: str) -> Optional[MetricEvidence]:
        for snapshot in self.snapshots:
            if snapshot.evidence_id == evidence_id:
                return snapshot
        return None

    def has_deployment(self, deployment_id: Optional[str] = None) -> bool:
        if deployment_id is not None:
            return any(d.deployment_id == str(deployment_id) for d in self.deployments)
        return bool(self.deployments)

    def has_past_incident(self, incident_id: Optional[str] = None) -> bool:
        if incident_id is not None:
            return any(p.incident_id == str(incident_id) for p in self.similar_past)
        return bool(self.similar_past)

    def max_deviation(self) -> tuple[Optional[str], float]:
        """(metric, |deviation %|) for the most deviated latest reading."""
        return top_metric_for(self.latest_snapshot())

    def as_prompt_dict(self) -> dict[str, Any]:
        """JSON-ready shape handed to the LLM. No secrets, no raw tokens."""
        return {
            "service": {"id": self.service_id, "name": self.service_name},
            "detected_at": self.detected_at.isoformat(),
            "time_bucket": self.time_bucket,
            "baseline": self.baseline.as_dict(),
            "recent_snapshots": [s.as_dict() for s in self.snapshots],
            "deployments": [d.as_dict() for d in self.deployments],
            "similar_past_incidents": [p.as_dict() for p in self.similar_past],
        }


def top_metric_for(latest: Optional[MetricEvidence]) -> tuple[Optional[str], float]:
    """(metric, |deviation %|) of the largest deviation in one reading.

    Defined once here and reused by EvidenceBundle.max_deviation, the
    severity rule and the rule-based analyser — one ranking rule, three
    callers, so they can never disagree about "which metric was worst".
    """
    if latest is None:
        return None, 0.0
    metric = max(
        METRIC_NAMES, key=lambda name: abs(latest.deviations_pct.get(name, 0.0))
    )
    return metric, abs(latest.deviations_pct.get(metric, 0.0))