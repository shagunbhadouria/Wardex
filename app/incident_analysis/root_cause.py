"""Builds `root_cause` from Guard-validated claim fields only (D5).

The Analysis node's free-text `root_cause` and each claim's `statement`
are unchecked narrative: the Guard validates only structured fields
(cited evidence ids, metric deviation/direction, deployment and
past-incident existence). Copying the model's prose could store an
unsupported cause (for example "a traffic increase caused it") beside a
supported claim. The final root cause is built here from the validated
fields of supported claims instead.
"""

from typing import Optional

from app.incident_analysis.analysis_schemas import Claim
from app.incident_analysis.enums import ClaimDirection, ClaimType
from app.incident_analysis.evidence import (
    EVIDENCE_ID_SEPARATOR,
    METRIC_EVIDENCE_KIND,
    EvidenceBundle,
)


def _format_number(value: Optional[float]) -> str:
    if value is None:
        return "an unknown value"
    return "%.2f" % value


def _metric_sentence(bundle: EvidenceBundle, claim: Claim) -> str:
    metric = claim.metric.value  # type: ignore[union-attr]
    cited = [
        bundle.snapshot_by_id(evidence_id)
        for evidence_id in claim.evidence_ids
        if evidence_id.startswith(
            METRIC_EVIDENCE_KIND + EVIDENCE_ID_SEPARATOR
        )
    ]
    snapshots = [snapshot for snapshot in cited if snapshot is not None]
    direction = claim.direction or (
        ClaimDirection.DECREASE
        if claim.claim_type == ClaimType.METRIC_DROP
        else ClaimDirection.INCREASE
    )
    if direction == ClaimDirection.INCREASE:
        snapshot = max(
            snapshots, key=lambda item: item.deviations_pct.get(metric, 0.0)
        )
        verb = "rose"
    else:
        snapshot = min(
            snapshots, key=lambda item: item.deviations_pct.get(metric, 0.0)
        )
        verb = "fell"
    deviation = snapshot.deviations_pct.get(metric, 0.0)
    baseline = bundle.baseline.means.get(metric)
    observed = snapshot.values.get(metric)
    return "%s %s %.2f%% from a baseline of %s to an observed %s." % (
        metric,
        verb,
        abs(deviation),
        _format_number(baseline),
        _format_number(observed),
    )


def _deployment_sentence(claim: Claim) -> str:
    if claim.deployment_id:
        return (
            "Deployment %s occurred within the evidence lookback window."
            % claim.deployment_id
        )
    return "A recent deployment occurred within the evidence lookback window."


def _past_incident_sentence(claim: Claim) -> str:
    if claim.incident_id:
        return (
            "Resolved past incident %s matched the incident fingerprint."
            % claim.incident_id
        )
    return "A matching resolved past incident exists in the evidence bundle."


def build_root_cause(bundle: EvidenceBundle, claims: list[Claim]) -> str:
    """Joins one validated sentence per supported claim, in claim order."""
    sentences: list[str] = []
    for claim in claims:
        if claim.claim_type in (ClaimType.METRIC_SPIKE, ClaimType.METRIC_DROP):
            sentences.append(_metric_sentence(bundle, claim))
        elif claim.claim_type == ClaimType.RECENT_DEPLOYMENT:
            sentences.append(_deployment_sentence(claim))
        elif claim.claim_type == ClaimType.MATCHES_PAST_INCIDENT:
            sentences.append(_past_incident_sentence(claim))
    return " ".join(sentences)
