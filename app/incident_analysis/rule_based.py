"""Deterministic, non-AI incident analysis (Phase 7, 5.1 — Rule R-95).

This module is not a prototype and not a placeholder: it is the permanent
fallback that runs when the primary LLM fails, when Ollama also fails, and
when the pipeline blows its wall-clock budget. It therefore has to produce
the SAME output structure as the Analysis node
(app.incident_analysis.analysis_schemas.AnalysisResult) from the same
evidence bundle, so nothing downstream has to branch on "was an LLM
involved".

Every number here is traceable to a stored row: deviations are computed
against the baseline in the bundle (app.incident_analysis.evidence), and
every claim cites the evidence ids that support it — which means the
Correlation Guard validates rule-based claims through exactly the same
code path as LLM claims. That is deliberate: a fallback that bypassed the
Guard would be an unvalidated second path to the same decision.
"""

from typing import Optional

from app.config import settings
from app.incident_analysis.analysis_schemas import AnalysisOutput, AnalysisResult, Claim
from app.incident_analysis.enums import (
    AnalysisSource,
    ClaimDirection,
    ClaimMetric,
    ClaimType,
    RecommendedAction,
)
from app.incident_analysis.evidence import (
    METRIC_NAMES,
    EvidenceBundle,
    MetricEvidence,
    top_metric_for,
)
from app.incident_analysis.evidence_builder import classify_anomaly, classify_severity

#: Confidence of the rule-based answer, as a documented deterministic
#: function: BASE + STEP per metric claim, capped at MAX. It never claims
#: 1.0 — a heuristic that names the biggest deviation is honest about
#: being a heuristic, unlike an LLM's self-reported confidence.
RULE_BASED_CONFIDENCE_BASE = 0.5
RULE_BASED_CONFIDENCE_STEP = 0.1
RULE_BASED_CONFIDENCE_MAX = 0.8

#: Top metric -> recommended action. Deterministic and documented: a hot
#: CPU/memory needs a restart, latency needs more headroom, an error-rate
#: spike needs a human because a restart does not fix a code bug.
_METRIC_TO_ACTION: dict[str, RecommendedAction] = {
    "cpu_percent": RecommendedAction.CONTAINER_RESTART,
    "memory_percent": RecommendedAction.CONTAINER_RESTART,
    "api_latency_ms": RecommendedAction.RESOURCE_SCALE_UP,
    "error_rate": RecommendedAction.ALERT_ESCALATION,
}

_METRIC_LABEL: dict[str, str] = {
    "cpu_percent": "CPU",
    "memory_percent": "memory",
    "error_rate": "error rate",
    "api_latency_ms": "API latency",
}


def _metric_claims(latest: MetricEvidence, threshold_pct: float) -> list[Claim]:
    """One claim per metric that actually breached the threshold."""
    claims: list[Claim] = []
    for metric in METRIC_NAMES:
        deviation = latest.deviations_pct.get(metric, 0.0)
        if abs(deviation) < threshold_pct:
            continue
        direction = (
            ClaimDirection.INCREASE if deviation > 0 else ClaimDirection.DECREASE
        )
        claims.append(
            Claim(
                claim_type=(
                    ClaimType.METRIC_SPIKE if deviation > 0 else ClaimType.METRIC_DROP
                ),
                statement=(
                    f"{_METRIC_LABEL[metric]} moved {deviation:+.1f}% versus the "
                    f"{settings.EVIDENCE_BASELINE_WINDOW_MINUTES}-minute baseline "
                    f"(latest {latest.values[metric]:.2f})."
                ),
                evidence_ids=[latest.evidence_id, f"baseline:{metric}"],
                metric=ClaimMetric(metric),
                direction=direction,
            )
        )
    return claims


def _context_claims(bundle: EvidenceBundle) -> list[Claim]:
    """Deployment / past-incident context claims, when that evidence exists."""
    claims: list[Claim] = []
    if bundle.deployments:
        deployment = bundle.deployments[0]
        claims.append(
            Claim(
                claim_type=ClaimType.RECENT_DEPLOYMENT,
                statement=(
                    f"Deployment {deployment.commit_sha[:8]} by "
                    f"{deployment.author_github} landed at "
                    f"{deployment.deployed_at.isoformat()} inside the lookback "
                    "window."
                ),
                evidence_ids=[deployment.evidence_id],
                deployment_id=deployment.deployment_id,
            )
        )
    if bundle.similar_past:
        past = bundle.similar_past[0]
        claims.append(
            Claim(
                claim_type=ClaimType.MATCHES_PAST_INCIDENT,
                statement=(
                    f"Resolved incident {past.incident_id} has the same "
                    f"fingerprint ({past.anomaly_type or 'unknown type'}, "
                    f"time bucket {bundle.time_bucket})."
                ),
                evidence_ids=[past.evidence_id],
                incident_id=past.incident_id,
            )
        )
    return claims


def _root_cause_text(
    latest: Optional[MetricEvidence], claims: list[Claim], threshold_pct: float
) -> str:
    """Names the deviating metric(s), or says plainly that none did."""
    metric_claims = [
        claim
        for claim in claims
        if claim.claim_type in (ClaimType.METRIC_SPIKE, ClaimType.METRIC_DROP)
    ]
    if latest is None:
        return (
            "No metric snapshots were available for the incident window, so no "
            "metric cause can be named."
        )
    if not metric_claims:
        return (
            f"No metric deviated by {threshold_pct:.0f}% or more from the "
            "baseline; the anomaly score alone triggered this incident."
        )
    parts: list[str] = []
    for claim in metric_claims:
        metric_name = claim.metric.value if claim.metric else "metric"
        if claim.metric:
            deviation = latest.deviations_pct.get(claim.metric.value, 0.0)
        else:
            deviation = 0.0
        dev_str = f"{deviation:+.1f}%"
        parts.append(f"({metric_name} {dev_str})")
    return (
        "Deterministic analysis: the largest deviation is "
        + ", ".join(parts)
        + f" against a {latest.recorded_at.isoformat()} reading."
    )


def _confidence(claim_count: int) -> float:
    if claim_count == 0:
        return RULE_BASED_CONFIDENCE_BASE
    raised = RULE_BASED_CONFIDENCE_BASE + RULE_BASED_CONFIDENCE_STEP * claim_count
    return round(min(raised, RULE_BASED_CONFIDENCE_MAX), 4)


def _action_for(latest: Optional[MetricEvidence]) -> RecommendedAction:
    """Top metric -> recommended action, via the shared ranking rule."""
    top_metric, _deviation = top_metric_for(latest)
    return _METRIC_TO_ACTION.get(top_metric or "", RecommendedAction.ALERT_ESCALATION)


def analyse_with_rules(bundle: EvidenceBundle) -> AnalysisOutput:
    """Produces the Analysis node's output shape from evidence alone."""
    threshold_pct = settings.CORRELATION_GUARD_MIN_DEVIATION_PCT
    latest = bundle.latest_snapshot()
    claims = _metric_claims(latest, threshold_pct) if latest else []
    claims += _context_claims(bundle)
    return AnalysisOutput(
        root_cause=_root_cause_text(latest, claims, threshold_pct),
        confidence=_confidence(len(claims)),
        recommended_action=(
            _action_for(latest) if claims else RecommendedAction.ALERT_ESCALATION
        ),
        claims=claims,
    )


def rule_based_result(bundle: EvidenceBundle) -> AnalysisResult:
    """The Guard-validated rule-based result the task can persist.

    Claims are validated through the same Guard as LLM claims rather than
    trusted by construction (see module docstring). A rule-based claim can
    still be rejected — e.g. when no baseline rows exist, so no metric
    deviation is provable — and that rejection is honest information.
    """
    # Imported inside the function on purpose: app.incident_analysis.guard
    # imports nothing from this module, but keeping this edge local makes
    # the direction of the dependency explicit (rule_based -> guard, never
    # the reverse) and avoids an import cycle if guard ever wants to call a
    # rule-based helper.
    from app.incident_analysis.guard import apply_guard

    output = analyse_with_rules(bundle)
    anomaly_type, _top_metric = classify_anomaly(
        bundle.latest_snapshot(), settings.CORRELATION_GUARD_MIN_DEVIATION_PCT
    )
    _metric, deviation_pct = bundle.max_deviation()
    return apply_guard(
        bundle,
        output,
        anomaly_type=anomaly_type,
        severity=classify_severity(bundle.latest_snapshot(), deviation_pct),
        source=AnalysisSource.RULE_BASED,
    )
