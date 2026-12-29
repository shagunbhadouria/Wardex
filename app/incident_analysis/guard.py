"""Correlation Guard — deterministic validation of every causal claim (5.4).

This module is the project's actual differentiator (Blueprint v2 1.3): the
LLM's output is never trusted directly. Each claim it produces is checked
against the evidence bundle by ordinary Python — cited evidence must
exist, metric claims must clear a configured deviation threshold in the
stated direction, deployment claims must point at a real deployment inside
the lookback window, and past-incident claims must match a resolved
incident in `similar_past`. Anything unsupported is REMOVED and reported
in `rejected_claims` with a machine-readable reason.

No LLM, no network, no randomness: same bundle + same claims always
produces the same verdict, which is what makes this auditable.
"""

from typing import Optional

from app.config import settings
from app.incident_analysis.analysis_schemas import (
    AnalysisOutput,
    AnalysisResult,
    Claim,
    RejectedClaim,
)
from app.incident_analysis.enums import (
    AnalysisSource,
    AnomalyType,
    ClaimDirection,
    ClaimType,
    RecommendedAction,
    RejectionReason,
    Severity,
)
from app.incident_analysis.evidence import (
    EVIDENCE_ID_SEPARATOR,
    METRIC_EVIDENCE_KIND,
    EvidenceBundle,
)
from app.incident_analysis.root_cause import build_root_cause

#: Root cause text used when nothing survives validation. Replacing the
#: model's narrative is deliberate: showing an LLM's confident cause with
#: zero evidence behind it is exactly the failure this project exists to
#: prevent, so the honest statement wins over the fluent one.
ALL_REJECTED_ROOT_CAUSE = (
    "Correlation Guard rejected every submitted causal claim: no statement "
    "was supported by stored metric, deployment or past-incident evidence."
)
NO_CLAIMS_ROOT_CAUSE = (
    "The analysis produced no causal claims, so no root cause is asserted; "
    "escalating for human review."
)


def final_confidence(
    llm_confidence: float, supported_count: int, total_count: int
) -> float:
    """Documented deterministic confidence (5.4).

    `confidence = llm_confidence * (supported_claims / total_claims)`,
    rounded to 4 dp; 0.0 when there were no claims at all. It can only go
    down — the model cannot raise its own confidence by claiming more.
    """
    if total_count == 0:
        return 0.0
    ratio = supported_count / total_count
    return round(max(0.0, min(1.0, llm_confidence)) * ratio, 4)


def _metric_claim_rejection(
    bundle: EvidenceBundle, claim: Claim, threshold_pct: float
) -> Optional[RejectedClaim]:
    """Checks a metric_spike / metric_drop claim against cited readings."""
    if claim.metric is None:
        return _reject(
            claim,
            RejectionReason.UNKNOWN_CLAIM_TARGET,
            "metric claim did not name a metric",
        )
    metric = claim.metric.value
    cited = [
        bundle.snapshot_by_id(evidence_id)
        for evidence_id in claim.evidence_ids
        if evidence_id.startswith(
            METRIC_EVIDENCE_KIND + EVIDENCE_ID_SEPARATOR
        )
    ]
    snapshots = [snapshot for snapshot in cited if snapshot is not None]
    if not snapshots:
        return _reject(
            claim,
            RejectionReason.UNKNOWN_CLAIM_TARGET,
            "metric claim cited no metric_snapshot evidence",
        )

    direction = claim.direction or (
        ClaimDirection.DECREASE
        if claim.claim_type == ClaimType.METRIC_DROP
        else ClaimDirection.INCREASE
    )
    deviations = [
        snapshot.deviations_pct.get(metric, 0.0) for snapshot in snapshots
    ]
    if direction == ClaimDirection.INCREASE:
        best = max(deviations)
        supported = best >= threshold_pct
    else:
        best = min(deviations)
        supported = best <= -threshold_pct
    if supported:
        return None
    # Use % formatting to avoid flake8 E231 false positive with :.2f format spec
    return _reject(
        claim,
        RejectionReason.INSUFFICIENT_DEVIATION,
        "%s deviated %+.2f%% in the cited reading(s); %s needs at least %.0f%%"
        % (metric, best, direction.value, threshold_pct),
    )


def _deployment_claim_rejection(
    bundle: EvidenceBundle, claim: Claim
) -> Optional[RejectedClaim]:
    if bundle.has_deployment(claim.deployment_id):
        return None
    return _reject(
        claim,
        RejectionReason.NO_RECENT_DEPLOYMENT,
        "no deployment on this service inside the "
        "%d-minute lookback"
        % settings.EVIDENCE_DEPLOYMENT_LOOKBACK_MINUTES
        + (f" matched {claim.deployment_id}" if claim.deployment_id else ""),
    )


def _past_incident_rejection(
    bundle: EvidenceBundle, claim: Claim
) -> Optional[RejectedClaim]:
    if bundle.has_past_incident(claim.incident_id):
        return None
    return _reject(
        claim,
        RejectionReason.NO_MATCHING_PAST_INCIDENT,
        "no resolved incident with this fingerprint is stored",
    )


def _reject(claim: Claim, reason: RejectionReason, detail: str) -> RejectedClaim:
    return RejectedClaim(claim=claim.as_dict(), reason=reason, detail=detail)


def check_claim(
    bundle: EvidenceBundle, claim: Claim, threshold_pct: float
) -> Optional[RejectedClaim]:
    """Returns None if the claim is supported, else why it was rejected.

    Order matters and is documented: structural checks (was anything
    cited, does every cited id exist) run before semantic ones, so a
    hallucinated evidence id is reported as such rather than as a vague
    deviation failure.
    """
    if not claim.evidence_ids:
        return _reject(
            claim,
            RejectionReason.NO_EVIDENCE_CITED,
            "claim cited no evidence ids",
        )
    unknown = sorted(set(claim.evidence_ids) - bundle.evidence_ids())
    if unknown:
        return _reject(
            claim,
            RejectionReason.UNKNOWN_EVIDENCE_ID,
            "cited evidence does not exist: %s" % ", ".join(unknown),
        )

    if claim.claim_type in (ClaimType.METRIC_SPIKE, ClaimType.METRIC_DROP):
        return _metric_claim_rejection(bundle, claim, threshold_pct)
    if claim.claim_type == ClaimType.RECENT_DEPLOYMENT:
        return _deployment_claim_rejection(bundle, claim)
    if claim.claim_type == ClaimType.MATCHES_PAST_INCIDENT:
        return _past_incident_rejection(bundle, claim)
    # Defensive: the enum is closed, so this is unreachable today. Kept so
    # adding a claim type without adding its check fails closed (rejected)
    # instead of silently accepting every claim of the new type.
    return _reject(
        claim,
        RejectionReason.UNSUPPORTED_CLAIM_TYPE,
        "no validation rule for claim_type=%s" % claim.claim_type,
    )


def validate_claims(
    bundle: EvidenceBundle, claims: list[Claim], threshold_pct: float
) -> tuple[list[Claim], list[RejectedClaim]]:
    supported: list[Claim] = []
    rejected: list[RejectedClaim] = []
    for claim in claims:
        rejection = check_claim(bundle, claim, threshold_pct)
        if rejection is None:
            supported.append(claim)
        else:
            rejected.append(rejection)
    return supported, rejected


def apply_guard(
    bundle: EvidenceBundle,
    output: AnalysisOutput,
    *,
    anomaly_type: str,
    severity: str,
    source: AnalysisSource = AnalysisSource.LLM,
) -> AnalysisResult:
    """Produces the final, validated AnalysisResult.

    `anomaly_type` and `severity` come from the Coordinator node (or the
    deterministic classifier on the fallback path); everything else is
    filtered here.
    """
    threshold_pct = settings.CORRELATION_GUARD_MIN_DEVIATION_PCT
    supported, rejected = validate_claims(bundle, output.claims, threshold_pct)
    confidence = final_confidence(output.confidence, len(supported), len(output.claims))

    if not supported:
        return AnalysisResult(
            anomaly_type=AnomalyType(anomaly_type),
            severity=Severity(severity),
            root_cause=(
                ALL_REJECTED_ROOT_CAUSE if output.claims else NO_CLAIMS_ROOT_CAUSE
            ),
            confidence=0.0,
            recommended_action=RecommendedAction.ALERT_ESCALATION,
            claims=[],
            rejected_claims=rejected,
            source=source,
            narrative_unverified=True,
        )

    return AnalysisResult(
        anomaly_type=AnomalyType(anomaly_type),
        severity=Severity(severity),
        # D5 (revised): built from validated claim fields, never model prose
        # or claim.statement text, which the Guard does not validate.
        root_cause=build_root_cause(bundle, supported),
        confidence=confidence,
        recommended_action=output.recommended_action,
        claims=supported,
        rejected_claims=rejected,
        source=source,
        # The recommendation and claim statements remain unchecked text.
        narrative_unverified=True,
    )
