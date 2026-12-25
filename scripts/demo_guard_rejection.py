"""Offline, clearly labelled Correlation Guard rejection demo.

This runs the REAL `app.incident_analysis.guard.apply_guard` on a synthetic
evidence bundle built in memory. It does not call an LLM, does not write to
the database, and does not touch the live pipeline. It exists because live
runs can legitimately have 0 rejected claims: the model cited claims that
matched real evidence. This script shows the same Guard rejecting a
hallucinated claim when one is actually submitted.

Run:
    python scripts/demo_guard_rejection.py
"""

from datetime import datetime, timezone

from app.incident_analysis.analysis_schemas import AnalysisOutput, Claim
from app.incident_analysis.enums import ClaimDirection, ClaimType
from app.incident_analysis.evidence import (
    Baseline,
    EvidenceBundle,
    MetricEvidence,
)
from app.incident_analysis.guard import apply_guard


def main() -> int:
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    bundle = EvidenceBundle(
        service_id="22222222-2222-2222-2222-222222222222",
        service_name="demo-payment-api",
        detected_at=now,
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
            sample_count=20,
        ),
        snapshots=[
            MetricEvidence(
                snapshot_id=1,
                recorded_at=now,
                values={
                    "cpu_percent": 95.0,
                    "memory_percent": 40.0,
                    "error_rate": 0.1,
                    "api_latency_ms": 120.0,
                },
                is_anomalous=True,
                anomaly_score=-0.4,
                deviations_pct={
                    "cpu_percent": 150.0,
                    "memory_percent": 2.0,
                    "error_rate": 5.0,
                    "api_latency_ms": 10.0,
                },
            )
        ],
        deployments=[],
        similar_past=[],
        incident_id="11111111-1111-1111-1111-111111111111",
    )
    output = AnalysisOutput(
        root_cause="CPU saturation; an invented deployment caused it.",
        confidence=0.9,
        recommended_action="container_restart",
        claims=[
            Claim(
                claim_type=ClaimType.METRIC_SPIKE,
                statement="CPU rose 150% versus baseline.",
                evidence_ids=["metric:1", "baseline:cpu_percent"],
                metric="cpu_percent",
                direction=ClaimDirection.INCREASE,
            ),
            Claim(
                claim_type=ClaimType.RECENT_DEPLOYMENT,
                statement="Deployment 99999999 caused the spike.",
                evidence_ids=["deployment:99999999"],
                deployment_id="99999999",
            ),
        ],
    )

    result = apply_guard(
        bundle, output, anomaly_type="cpu_spike", severity="high"
    )
    print("DEMO ONLY: synthetic evidence bundle, real Correlation Guard code.")
    print(f"supported_claims: {len(result.claims)}")
    print(f"rejected_claims: {len(result.rejected_claims)}")
    for rejection in result.rejected_claims:
        print(
            f"  rejected reason={rejection.reason.value} "
            f"detail={rejection.detail}"
        )
    print(f"root_cause: {result.root_cause}")
    print(f"confidence: {result.confidence}")
    if not result.rejected_claims:
        print("EXPECTED A REJECTION BUT NONE HAPPENED")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
