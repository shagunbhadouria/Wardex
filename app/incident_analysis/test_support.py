"""Shared builders for Phase 7 tests (R-17: co-located with the code).

Not a test module itself — it contains no tests, only constructors used by
test_guard/test_graph/test_rule_based, so each test states the evidence it
cares about instead of re-deriving a bundle by hand.

`FakeLlm` deliberately implements the LlmClient surface (a `complete(**kw)`
returning LlmResult) and records every call, so graph tests assert WHAT the
system did with a given LLM answer — never that an LLM was reached (R-102).
"""

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.incident_analysis.evidence import (
    Baseline,
    DeploymentEvidence,
    EvidenceBundle,
    MetricEvidence,
    PastIncidentEvidence,
)
from app.incident_analysis.llm_types import LlmResult

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def make_metric(
    snapshot_id: int = 1,
    *,
    cpu_percent: float = 95.0,
    memory_percent: float = 40.0,
    error_rate: float = 0.1,
    api_latency_ms: float = 120.0,
    deviations_pct: Optional[dict[str, float]] = None,
    recorded_at: Optional[datetime] = None,
    is_anomalous: bool = True,
) -> MetricEvidence:
    return MetricEvidence(
        snapshot_id=snapshot_id,
        recorded_at=recorded_at or NOW,
        values={
            "cpu_percent": cpu_percent,
            "memory_percent": memory_percent,
            "error_rate": error_rate,
            "api_latency_ms": api_latency_ms,
        },
        is_anomalous=is_anomalous,
        anomaly_score=-0.4,
        deviations_pct=deviations_pct
        or {
            "cpu_percent": 150.0,
            "memory_percent": 2.0,
            "error_rate": 5.0,
            "api_latency_ms": 10.0,
        },
    )


def make_bundle(
    *,
    snapshots: Optional[list[MetricEvidence]] = None,
    deployments: Optional[list[DeploymentEvidence]] = None,
    similar_past: Optional[list[PastIncidentEvidence]] = None,
    baseline_sample_count: int = 20,
    incident_id: Optional[str] = "11111111-1111-1111-1111-111111111111",
) -> EvidenceBundle:
    return EvidenceBundle(
        service_id="22222222-2222-2222-2222-222222222222",
        service_name="payment-service",
        detected_at=NOW,
        time_bucket="12",
        baseline=Baseline(
            means={
                "cpu_percent": 38.0,
                "memory_percent": 39.0,
                "error_rate": 0.095,
                "api_latency_ms": 109.0,
            },
            stds={
                "cpu_percent": 2.0,
                "memory_percent": 2.0,
                "error_rate": 0.01,
                "api_latency_ms": 5.0,
            },
            sample_count=baseline_sample_count,
        ),
        snapshots=snapshots if snapshots is not None else [make_metric()],
        deployments=deployments or [],
        similar_past=similar_past or [],
        incident_id=incident_id,
    )


def make_deployment(
    deployment_id: str = "33333333-3333-3333-3333-333333333333",
    *,
    deployed_at: Optional[datetime] = None,
) -> DeploymentEvidence:
    return DeploymentEvidence(
        deployment_id=deployment_id,
        commit_sha="abc123def456",  # pragma: allowlist secret
        author_github="dev-arjun",
        deployed_at=deployed_at or (NOW - timedelta(minutes=10)),
        risk_score=71.5,
        outcome=None,
    )


def make_past_incident(
    incident_id: str = "44444444-4444-4444-4444-444444444444",
) -> PastIncidentEvidence:
    return PastIncidentEvidence(
        incident_id=incident_id,
        anomaly_type="cpu_spike",
        severity="high",
        root_cause="CPU saturation after a hot deploy",
        resolved_at=NOW - timedelta(days=3),
    )


class FakeLlm:
    """Scripted stand-in for LlmClient (R-102).

    Each entry in `responses` is either a string (returned as the completion
    text) or an exception instance (raised). `error` raises on every call,
    which is how the "both providers failed" path is exercised without any
    network access.
    """

    def __init__(
        self,
        responses: Optional[list[Any]] = None,
        *,
        error: Optional[Exception] = None,
        delay_seconds: float = 0.0,
    ) -> None:
        self.responses = list(responses or [])
        self.error = error
        self.delay_seconds = delay_seconds
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        *,
        stage: str,
        incident_id: Any,
        model_role: str,
        messages: list[dict[str, str]],
        json_mode: bool = False,
        timeout_seconds: Optional[float] = None,
    ) -> LlmResult:
        self.calls.append(
            {
                "stage": stage,
                "incident_id": incident_id,
                "model_role": model_role,
                "messages": messages,
                "json_mode": json_mode,
            }
        )
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("FakeLlm ran out of scripted responses")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return LlmResult(
            text=item,
            model="fake/model",
            prompt_tokens=100,
            completion_tokens=50,
            latency_ms=1,
        )

    def stages(self) -> list[str]:
        return [call["stage"] for call in self.calls]


VALID_ANALYSIS_JSON = """
{
  "root_cause": "CPU saturation on payment-service after sustained load",
  "confidence": 0.9,
  "recommended_action": "container_restart",
  "claims": [
    {
      "claim_type": "metric_spike",
      "statement": "CPU rose 150% versus baseline",
      "evidence_ids": ["metric:1", "baseline:cpu_percent"],
      "metric": "cpu_percent",
      "direction": "increase"
    }
  ]
}
"""

HALLUCINATING_ANALYSIS_JSON = """
{
  "root_cause": "Memory exhaustion caused the outage",
  "confidence": 0.95,
  "recommended_action": "container_restart",
  "claims": [
    {
      "claim_type": "metric_spike",
      "statement": "Memory rose 300% versus baseline",
      "evidence_ids": ["metric:1", "baseline:memory_percent"],
      "metric": "memory_percent",
      "direction": "increase"
    },
    {
      "claim_type": "recent_deployment",
      "statement": "Deployment 99999999 introduced the leak",
      "evidence_ids": ["deployment:99999999"],
      "deployment_id": "99999999"
    },
    {
      "claim_type": "metric_spike",
      "statement": "CPU rose 150% versus baseline",
      "evidence_ids": ["metric:1"],
      "metric": "cpu_percent",
      "direction": "increase"
    }
  ]
}
"""

COORDINATOR_JSON = '{"anomaly_type": "cpu_spike", "severity": "high"}'
