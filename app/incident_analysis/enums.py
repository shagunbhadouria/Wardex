"""Closed categorical values for incident analysis (Rule R-35).

Every one of these is compared in business logic, so every one is an enum
rather than a raw string literal. The LLM is asked for these values and
its output is validated against them by Pydantic (app.incident_analysis.
analysis_schemas), which is the whole point: a closed enum means a model
cannot invent a seventh claim type and have it silently accepted.
"""

from enum import Enum


class IncidentStatus(str, Enum):
    """`incidents.status` values used by Phase 7 (Blueprint v2 2.3/2.4)."""

    OPEN = "open"
    ANALYZING = "analyzing"
    DIAGNOSED = "diagnosed"
    RESOLVED = "resolved"
    FAILED = "failed"


class Severity(str, Enum):
    """Severity classification written by the Coordinator node (5.4)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AnomalyType(str, Enum):
    """Which signal deviated most — the deterministic classification.

    Also the `anomaly_type` component of the incident fingerprint (5.2),
    so the same small set of values drives both the incident record and
    the similar-past-incident lookup.
    """

    CPU_SPIKE = "cpu_spike"
    MEMORY_SPIKE = "memory_spike"
    ERROR_RATE_SPIKE = "error_rate_spike"
    LATENCY_SPIKE = "latency_spike"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class ClaimType(str, Enum):
    """CLOSED set of causal claim types the Analysis node may emit (5.4).

    The Correlation Guard has exactly one deterministic check per member;
    anything outside this set fails Pydantic validation and the whole
    structured response is treated as malformed (repair retry, then the
    rule-based fallback).
    """

    METRIC_SPIKE = "metric_spike"
    METRIC_DROP = "metric_drop"
    RECENT_DEPLOYMENT = "recent_deployment"
    MATCHES_PAST_INCIDENT = "matches_past_incident"


class ClaimDirection(str, Enum):
    """Direction of a metric claim, checked against baseline deviation."""

    INCREASE = "increase"
    DECREASE = "decrease"


class ClaimMetric(str, Enum):
    """The four metric columns a claim may cite (Blueprint v2 2.3).

    Restricted to a closed enum so the Guard never has to resolve an
    arbitrary attribute name against the metric_snapshots row.
    """

    CPU_PERCENT = "cpu_percent"
    MEMORY_PERCENT = "memory_percent"
    ERROR_RATE = "error_rate"
    API_LATENCY_MS = "api_latency_ms"


class RecommendedAction(str, Enum):
    """The three actions Phase 8 is allowed to consider executing (2.3).

    Phase 7 only ever *recommends*: nothing in this phase executes an
    action (self-healing is Phase 8 scope).
    """

    CONTAINER_RESTART = "container_restart"
    RESOURCE_SCALE_UP = "resource_scale_up"
    ALERT_ESCALATION = "alert_escalation"


class AnalysisStage(str, Enum):
    """`analysis_status` event stages (Blueprint v2 2.4) + llm_call_log.

    COORDINATOR / ANALYZING / VALIDATING / COMPLETE / FAILED are the
    WebSocket payload values; POSTMORTEM is an llm_call_log stage only
    (the resolve endpoint is not part of the pipeline's status stream).
    """

    COORDINATOR = "coordinator"
    ANALYZING = "analyzing"
    VALIDATING = "validating"
    COMPLETE = "complete"
    FAILED = "failed"
    POSTMORTEM = "postmortem"


class AnalysisSource(str, Enum):
    """Which analyzer produced the final diagnosis (R-95: baseline first).

    RULE_BASED is the permanent non-AI fallback and is also what gets
    used when the pipeline exceeds its wall-clock budget.
    """

    LLM = "llm"
    RULE_BASED = "rule_based"


class RejectionReason(str, Enum):
    """Machine-readable reasons a claim was rejected (5.4, Guard output).

    Each value names the deterministic check that failed, so
    `rejected_claims` is auditable without reading Guard source.
    """

    NO_EVIDENCE_CITED = "no_evidence_cited"
    UNKNOWN_EVIDENCE_ID = "unknown_evidence_id"
    UNKNOWN_CLAIM_TARGET = "unknown_claim_target"
    INSUFFICIENT_DEVIATION = "insufficient_deviation"
    NO_RECENT_DEPLOYMENT = "no_recent_deployment"
    NO_MATCHING_PAST_INCIDENT = "no_matching_past_incident"
    UNSUPPORTED_CLAIM_TYPE = "unsupported_claim_type"
