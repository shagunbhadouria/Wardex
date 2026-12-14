"""Builds the evidence bundle from stored rows (Phase 7, 5.3).

Everything here is deterministic — no LLM, no guessing. The bundle is what
the Correlation Guard later validates every LLM claim against, so it must
be reproducible: same rows in, same bundle out.

Split from app.incident_analysis.evidence (the data model) to keep both
files under 300 lines (R-16).
"""

import statistics
from datetime import datetime, timedelta
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import settings
from app.deployment_risk.repository import DeploymentRepository
from app.incident_analysis.enums import AnomalyType
from app.incident_analysis.evidence import (
    METRIC_NAMES,
    Baseline,
    DeploymentEvidence,
    EvidenceBundle,
    MetricEvidence,
    PastIncidentEvidence,
    as_utc,
    percent_deviation,
)
from app.incident_analysis.repository import IncidentRepository
from app.ingestion.repository import MetricSnapshotRepository

#: Metric column -> fingerprint/claim anomaly type.
METRIC_TO_ANOMALY_TYPE: dict[str, str] = {
    "cpu_percent": AnomalyType.CPU_SPIKE.value,
    "memory_percent": AnomalyType.MEMORY_SPIKE.value,
    "error_rate": AnomalyType.ERROR_RATE_SPIKE.value,
    "api_latency_ms": AnomalyType.LATENCY_SPIKE.value,
}

# Severity thresholds, named rather than inline (R-34). Deliberately simple
# absolute rules: each is explainable in one sentence and none depends on
# the LLM, because this severity is also written at incident-creation time
# before any LLM has run.
SEVERITY_CRITICAL_DEVIATION_PCT = 200.0
SEVERITY_HIGH_DEVIATION_PCT = 100.0
SEVERITY_MEDIUM_DEVIATION_PCT = 50.0
SEVERITY_CRITICAL_CPU_PERCENT = 90.0
SEVERITY_CRITICAL_MEMORY_PERCENT = 90.0
SEVERITY_CRITICAL_ERROR_RATE = 5.0
SEVERITY_HIGH_ERROR_RATE = 1.0


def time_bucket_for(moment: datetime) -> str:
    """Hour-of-day bucket, e.g. "14" (Blueprint 1.2's "time bucket").

    Chosen over a rolling time window because it is stable, needs no second
    timestamp column, and is what makes "same failure at the same hour" a
    meaningful fingerprint component for a demo corpus.
    """
    return f"{as_utc(moment).hour:02d}"


def compute_baseline(rows: list[Any]) -> Baseline:
    """Mean/std per metric over the supplied (non-anomalous) rows."""
    if not rows:
        return Baseline(
            means={metric: None for metric in METRIC_NAMES},
            stds={},
            sample_count=0,
        )
    means: dict[str, Optional[float]] = {}
    stds: dict[str, float] = {}
    for metric in METRIC_NAMES:
        values = [float(getattr(row, metric)) for row in rows]
        means[metric] = round(statistics.fmean(values), 4)
        stds[metric] = round(statistics.pstdev(values), 4)
    return Baseline(means=means, stds=stds, sample_count=len(rows))


def _metric_evidence(row: Any, baseline: Baseline) -> MetricEvidence:
    values = {metric: float(getattr(row, metric)) for metric in METRIC_NAMES}
    deviations = {
        metric: percent_deviation(values[metric], baseline.means.get(metric))
        for metric in METRIC_NAMES
    }
    return MetricEvidence(
        snapshot_id=int(row.id),
        recorded_at=as_utc(row.recorded_at),
        values=values,
        is_anomalous=bool(row.is_anomalous),
        anomaly_score=(
            float(row.anomaly_score) if row.anomaly_score is not None else None
        ),
        deviations_pct=deviations,
    )


def classify_anomaly(
    latest: Optional[MetricEvidence], threshold_pct: float
) -> tuple[str, Optional[str]]:
    """Deterministic (anomaly_type, top_metric) from the latest reading.

    Two or more metrics past the threshold is `mixed`; the single largest
    deviation is still reported as `top_metric` because the fingerprint
    stores it (5.2).
    """
    if latest is None:
        return AnomalyType.UNKNOWN.value, None
    ranked = sorted(
        METRIC_NAMES,
        key=lambda metric: abs(latest.deviations_pct.get(metric, 0.0)),
        reverse=True,
    )
    breaching = [
        metric
        for metric in ranked
        if abs(latest.deviations_pct.get(metric, 0.0)) >= threshold_pct
    ]
    if not breaching:
        return AnomalyType.UNKNOWN.value, ranked[0] if ranked else None
    top_metric = ranked[0]
    if len(breaching) > 1:
        return AnomalyType.MIXED.value, top_metric
    return METRIC_TO_ANOMALY_TYPE[top_metric], top_metric


def classify_severity(latest: Optional[MetricEvidence], deviation_pct: float) -> str:
    """Deterministic severity for the incident row (5.2).

    Absolute saturation checks first (a service at 95% CPU matters more
    than its relative jump), then deviation magnitude.
    """
    if latest is None:
        return "medium"
    values = latest.values
    if (
        values.get("cpu_percent", 0.0) >= SEVERITY_CRITICAL_CPU_PERCENT
        or values.get("memory_percent", 0.0) >= SEVERITY_CRITICAL_MEMORY_PERCENT
        or values.get("error_rate", 0.0) >= SEVERITY_CRITICAL_ERROR_RATE
        or deviation_pct >= SEVERITY_CRITICAL_DEVIATION_PCT
    ):
        return "critical"
    if (
        values.get("error_rate", 0.0) >= SEVERITY_HIGH_ERROR_RATE
        or deviation_pct >= SEVERITY_HIGH_DEVIATION_PCT
    ):
        return "high"
    if deviation_pct >= SEVERITY_MEDIUM_DEVIATION_PCT:
        return "medium"
    return "low"


def select_baseline_rows(rows: list[Any], recent_ids: set[Any]) -> list[Any]:
    """Non-anomalous rows the baseline mean is computed from (LLM-002).

    Preferred rule: every non-anomalous row recorded BEFORE the first
    anomalous one. A service created minutes ago has fewer rows than
    EVIDENCE_RECENT_SNAPSHOT_LIMIT, so the old rule ("everything outside the
    recent window") selected nothing, every deviation computed to +0.00%,
    and the Guard rejected every claim as `insufficient_deviation` — a false
    rejection caused by the data shape, not by the model.

    Fallback, used while no row is flagged anomalous yet: the old rule, all
    non-anomalous rows outside the recent window. If that is also empty the
    baseline is honestly unavailable rather than invented.
    """
    clean = [row for row in rows if not bool(row.is_anomalous)]
    flagged = [row.id for row in rows if bool(row.is_anomalous)]
    if flagged:
        cutoff = min(flagged)
        before_incident = [row for row in clean if row.id < cutoff]
        if before_incident:
            return before_incident
    return [row for row in clean if row.id not in recent_ids]


def build_evidence(
    db: Session,
    *,
    service_id: UUID,
    service_name: str,
    detected_at: datetime,
    incident_id: Optional[UUID] = None,
    anomaly_type: Optional[str] = None,
) -> EvidenceBundle:
    """Builds the bundle for one incident (5.3), all via repositories.

    Recent window: the last EVIDENCE_RECENT_SNAPSHOT_LIMIT snapshots at or
    before `detected_at`. Baseline: the non-anomalous rows before the first
    anomalous one (see `select_baseline_rows`, LLM-002) — a spike never
    contributes to its own baseline, and a service with only a handful of
    rows still gets one.
    """
    detected = as_utc(detected_at)
    window_start = detected - timedelta(
        minutes=settings.EVIDENCE_BASELINE_WINDOW_MINUTES
    )
    rows = MetricSnapshotRepository(db).list_between(service_id, window_start, detected)
    recent_rows = rows[-settings.EVIDENCE_RECENT_SNAPSHOT_LIMIT :]
    recent_ids = {row.id for row in recent_rows}
    baseline_rows = select_baseline_rows(rows, recent_ids)
    baseline = compute_baseline(baseline_rows)
    snapshots = [_metric_evidence(row, baseline) for row in recent_rows]
    bucket = time_bucket_for(detected)

    deployments = [
        DeploymentEvidence(
            deployment_id=str(deployment.id),
            commit_sha=deployment.commit_sha,  # type: ignore[arg-type]
            author_github=deployment.author_github,  # type: ignore[arg-type]
            deployed_at=as_utc(deployment.deployed_at),  # type: ignore[arg-type]
            risk_score=(
                float(deployment.risk_score)
                if deployment.risk_score is not None
                else None
            ),
            outcome=deployment.outcome,  # type: ignore[arg-type]
        )
        for deployment in DeploymentRepository(db).list_between(
            service_id,
            detected - timedelta(minutes=settings.EVIDENCE_DEPLOYMENT_LOOKBACK_MINUTES),
            detected,
        )
    ]

    similar_past = [
        PastIncidentEvidence(
            incident_id=str(past.id),
            anomaly_type=past.anomaly_type,  # type: ignore[arg-type]
            severity=past.severity,  # type: ignore[arg-type]
            root_cause=past.root_cause,  # type: ignore[arg-type]
            resolved_at=(
                as_utc(past.resolved_at)  # type: ignore[arg-type]
                if past.resolved_at is not None
                else None
            ),
        )
        for past in IncidentRepository(db).list_similar_past(
            service_id=service_id,  # type: ignore[arg-type]
            anomaly_type=anomaly_type,
            time_bucket=bucket,
            exclude_id=incident_id or UUID(int=0),  # type: ignore[arg-type]
        )
    ]

    return EvidenceBundle(
        service_id=str(service_id),
        service_name=service_name,
        detected_at=detected,
        time_bucket=bucket,
        baseline=baseline,
        snapshots=snapshots,
        deployments=deployments,
        similar_past=similar_past,
        incident_id=str(incident_id) if incident_id else None,
    )
