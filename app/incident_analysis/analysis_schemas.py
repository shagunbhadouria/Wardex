"""Pydantic contracts for the analysis pipeline's structured output (5.4).

One shape for three producers — the LLM Analysis node, the rule-based
fallback, and the Correlation Guard's final result — so the Celery task
persists the same fields regardless of which one answered (R-93: an AI
component's output contract is defined before it is built).

The LLM's JSON is ALWAYS validated here, even when the provider claims to
support `response_format={"type": "json_object"}`: providers differ, and a
model that returns plausible-looking prose is exactly the failure mode
R-102 says must be tested.

Unknown extra keys are ignored rather than forbidden — a model that adds a
harmless "reasoning" field should not cost a repair retry — but every
field this code reads is strictly typed and closed-set, so an invented
claim_type or action is still a validation failure.
"""

from typing import Optional

from pydantic import BaseModel, Field

from app.incident_analysis.enums import (
    AnalysisSource,
    AnomalyType,
    ClaimDirection,
    ClaimMetric,
    ClaimType,
    RecommendedAction,
    RejectionReason,
    Severity,
)


class CoordinatorOutput(BaseModel):
    """The Coordinator node's parsed response: classification only (5.4).

    Deliberately tiny. The coordinator's job is routing/triage (which kind
    of incident is this, how bad), not cause analysis — that separation is
    what lets the two nodes use a cheap FAST model and an expensive SMART
    model respectively.
    """

    anomaly_type: AnomalyType
    severity: Severity


class Claim(BaseModel):
    """One causal claim, with the evidence it says supports it."""

    claim_type: ClaimType
    statement: str
    evidence_ids: list[str] = Field(default_factory=list)
    # Metric claims (metric_spike / metric_drop) must also carry these.
    metric: Optional[ClaimMetric] = None
    direction: Optional[ClaimDirection] = None
    # A deployment claim may name a specific deployment; a past-incident
    # claim may name a specific incident. When omitted, the Guard accepts
    # any qualifying item in the bundle rather than none (5.4).
    deployment_id: Optional[str] = None
    incident_id: Optional[str] = None

    def as_dict(self) -> dict:
        return self.model_dump(mode="json")


class AnalysisOutput(BaseModel):
    """The Analysis node's parsed structured response (5.4)."""

    root_cause: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    recommended_action: RecommendedAction
    claims: list[Claim] = Field(default_factory=list)


class RejectedClaim(BaseModel):
    """A claim removed by the Guard, with a machine-readable reason."""

    claim: dict
    reason: RejectionReason
    detail: str

    def as_dict(self) -> dict:
        return self.model_dump(mode="json")


class AnalysisResult(BaseModel):
    """The pipeline's final diagnosis — what the task persists (5.6)."""

    anomaly_type: AnomalyType
    severity: Severity
    root_cause: str
    confidence: float = Field(ge=0.0, le=1.0)
    recommended_action: RecommendedAction
    claims: list[Claim] = Field(default_factory=list)
    rejected_claims: list[RejectedClaim] = Field(default_factory=list)
    source: AnalysisSource
    #: D5 (revised): `root_cause` is now generated from supported claims'
    #: validated structured fields, not model prose. The free-text claim
    #: `statement` and `recommended_action` are still not validated by the
    #: Guard, so this flag stays True and no UI presents it as verified.
    #: Healing reads Guard-supported claims and the enumerated action.
    narrative_unverified: bool = True

    def supported_claims(self) -> list[Claim]:
        return self.claims

    def rejected_dicts(self) -> list[dict]:
        return [claim.as_dict() for claim in self.rejected_claims]
