"""Tests for the Correlation Guard (Rule R-44, R-45, R-66, R-102).

Every branch the Phase 7 review named is covered here, so a mutation in the
Guard's rules fails a named test instead of passing silently.
"""

from app.incident_analysis.analysis_schemas import AnalysisOutput, Claim
from app.incident_analysis.enums import (
    ClaimDirection,
    ClaimType,
    RecommendedAction,
    RejectionReason,
)
from app.incident_analysis.guard import (
    ALL_REJECTED_ROOT_CAUSE,
    NO_CLAIMS_ROOT_CAUSE,
    apply_guard,
    check_claim,
    final_confidence,
    validate_claims,
)
from app.incident_analysis.test_support import (
    make_bundle,
    make_deployment,
    make_metric,
    make_past_incident,
)

THRESHOLD = 25.0


def _claim(**overrides) -> Claim:
    base = dict(
        claim_type=ClaimType.METRIC_SPIKE,
        statement="CPU rose sharply versus baseline",
        evidence_ids=["metric:1", "baseline:cpu_percent"],
        metric="cpu_percent",
        direction="increase",
    )
    base.update(overrides)
    return Claim(**base)


def _output(*claims, confidence: float = 0.9) -> AnalysisOutput:
    return AnalysisOutput(
        root_cause="CPU saturation",
        confidence=confidence,
        recommended_action="container_restart",
        claims=list(claims) or [_claim()],
    )


def _run(output, bundle=None):
    return apply_guard(
        bundle or make_bundle(),
        output,
        anomaly_type="cpu_spike",
        severity="high",
    )


# --- P7-1: the id the prompt shows must resolve -----------------------------


def test_prompt_sample_evidence_id_resolves_against_real_bundle() -> None:
    bundle = make_bundle()
    assert "metric:1" in bundle.evidence_ids()
    assert check_claim(bundle, _claim(), THRESHOLD) is None


def test_guard_accepts_evidence_backed_claim() -> None:
    result = _run(_output())
    assert len(result.claims) == 1
    assert result.rejected_claims == []
    assert result.confidence > 0


# --- structural rejections --------------------------------------------------


def test_guard_rejects_uncorroborated_claim() -> None:
    rejection = check_claim(make_bundle(), _claim(evidence_ids=[]), THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.NO_EVIDENCE_CITED


def test_guard_rejects_claim_citing_nonexistent_evidence() -> None:
    claim = _claim(evidence_ids=["metric:999"])
    rejection = check_claim(make_bundle(), claim, THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.UNKNOWN_EVIDENCE_ID
    assert "metric:999" in rejection.detail


def test_guard_handles_empty_evidence() -> None:
    result = _run(_output(), bundle=make_bundle(snapshots=[]))
    assert result.claims == []
    assert result.rejected_claims


def test_metric_claim_without_metric_is_unknown_target() -> None:
    claim = _claim(metric=None)
    rejection = check_claim(make_bundle(), claim, THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.UNKNOWN_CLAIM_TARGET
    assert "did not name a metric" in rejection.detail


def test_metric_claim_citing_no_metric_evidence_is_unknown_target() -> None:
    claim = _claim(evidence_ids=["baseline:cpu_percent"])
    rejection = check_claim(make_bundle(), claim, THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.UNKNOWN_CLAIM_TARGET
    assert "no metric_snapshot evidence" in rejection.detail


# --- the deviation rule (P7-2) ----------------------------------------------


def test_deviation_below_threshold_is_rejected() -> None:
    bundle = make_bundle(snapshots=[make_metric(deviations_pct={
        "cpu_percent": 12.0,
        "memory_percent": 0.0,
        "error_rate": 0.0,
        "api_latency_ms": 0.0,
    })])
    rejection = check_claim(bundle, _claim(), THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.INSUFFICIENT_DEVIATION
    assert "+12.00%" in rejection.detail


def test_deviation_exactly_at_threshold_is_accepted() -> None:
    """Boundary: `>=` must accept an exact-threshold deviation."""
    bundle = make_bundle(snapshots=[make_metric(deviations_pct={
        "cpu_percent": THRESHOLD,
        "memory_percent": 0.0,
        "error_rate": 0.0,
        "api_latency_ms": 0.0,
    })])
    assert check_claim(bundle, _claim(), THRESHOLD) is None


def test_drop_claim_requires_a_negative_deviation() -> None:
    rising = make_bundle(snapshots=[make_metric(deviations_pct={
        "cpu_percent": 150.0,
        "memory_percent": 0.0,
        "error_rate": 0.0,
        "api_latency_ms": 0.0,
    })])
    claim = _claim(
        claim_type=ClaimType.METRIC_DROP,
        direction=ClaimDirection.DECREASE,
    )
    rejection = check_claim(rising, claim, THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.INSUFFICIENT_DEVIATION

    falling = make_bundle(snapshots=[make_metric(deviations_pct={
        "cpu_percent": -40.0,
        "memory_percent": 0.0,
        "error_rate": 0.0,
        "api_latency_ms": 0.0,
    })])
    assert check_claim(falling, claim, THRESHOLD) is None


# --- deployment and past-incident claims ------------------------------------


def _deployment_claim(deployment_id: str = "33333333-3333-3333-3333-333333333333"):
    return Claim(
        claim_type=ClaimType.RECENT_DEPLOYMENT,
        statement="a deploy landed just before the spike",
        evidence_ids=["deployment:33333333-3333-3333-3333-333333333333"],
        deployment_id=deployment_id,
    )


def test_deployment_claim_is_checked_against_the_bundle() -> None:
    bundle = make_bundle(deployments=[make_deployment()])
    assert check_claim(bundle, _deployment_claim(), THRESHOLD) is None

    rejection = check_claim(bundle, _deployment_claim("99999999"), THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.NO_RECENT_DEPLOYMENT


def test_deployment_claim_without_id_needs_any_deployment() -> None:
    """An id-less deployment claim is accepted only if a deploy is present.

    The cited id is a real metric id, so the structural check passes and the
    semantic rule is the one under test.
    """
    claim = Claim(
        claim_type=ClaimType.RECENT_DEPLOYMENT,
        statement="a deploy landed before the spike",
        evidence_ids=["metric:1"],
        deployment_id=None,
    )
    rejection = check_claim(make_bundle(), claim, THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.NO_RECENT_DEPLOYMENT

    with_deploy = make_bundle(deployments=[make_deployment()])
    assert check_claim(with_deploy, claim, THRESHOLD) is None


def test_past_incident_claim_is_checked_against_the_bundle() -> None:
    past = make_past_incident()
    claim = Claim(
        claim_type=ClaimType.MATCHES_PAST_INCIDENT,
        statement="the same spike happened before",
        evidence_ids=[f"incident:{past.incident_id}"],
        incident_id=past.incident_id,
    )
    assert check_claim(make_bundle(similar_past=[past]), claim, THRESHOLD) is None

    # No past incident in the bundle at all: the cited id does not exist.
    rejection = check_claim(make_bundle(), claim, THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.UNKNOWN_EVIDENCE_ID


def test_past_incident_claim_without_matching_row_is_rejected() -> None:
    """Cites a real evidence id, but names an incident not in similar_past.

    The structural check passes (the cited id exists), so the rejection is
    the semantic one — the rule this test exists to pin down.
    """
    present = make_past_incident("44444444-4444-4444-4444-444444444444")
    claim = Claim(
        claim_type=ClaimType.MATCHES_PAST_INCIDENT,
        statement="same as before",
        evidence_ids=[f"incident:{present.incident_id}"],
        incident_id="55555555-5555-5555-5555-555555555555",
    )
    bundle = make_bundle(similar_past=[present])
    rejection = check_claim(bundle, claim, THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.NO_MATCHING_PAST_INCIDENT


def test_unknown_claim_type_fails_closed() -> None:
    claim = Claim.model_construct(
        claim_type="teleportation",
        statement="unsupported",
        evidence_ids=["metric:1"],
        metric=None,
        direction=None,
        deployment_id=None,
        incident_id=None,
    )
    rejection = check_claim(make_bundle(), claim, THRESHOLD)
    assert rejection is not None
    assert rejection.reason == RejectionReason.UNSUPPORTED_CLAIM_TYPE


# --- confidence and result shaping ------------------------------------------


def test_final_confidence_math_and_clamping() -> None:
    assert final_confidence(0.9, 1, 2) == 0.45
    assert final_confidence(0.9, 0, 0) == 0.0
    assert final_confidence(1.5, 1, 1) == 1.0
    assert final_confidence(-0.5, 1, 1) == 0.0


def test_all_claims_rejected_forces_escalation() -> None:
    bad = Claim(
        claim_type=ClaimType.RECENT_DEPLOYMENT,
        statement="bad deploy",
        evidence_ids=["deployment:99999999"],
        deployment_id="99999999",
    )
    result = _run(_output(bad))
    assert result.claims == []
    assert result.root_cause == ALL_REJECTED_ROOT_CAUSE
    assert result.confidence == 0.0
    assert result.recommended_action == RecommendedAction.ALERT_ESCALATION


def test_no_claims_uses_the_no_claims_root_cause() -> None:
    result = apply_guard(
        make_bundle(),
        AnalysisOutput(
            root_cause="x",
            confidence=0.9,
            recommended_action="container_restart",
            claims=[],
        ),
        anomaly_type="cpu_spike",
        severity="high",
    )
    assert result.claims == []
    assert result.confidence == 0.0
    assert result.root_cause == NO_CLAIMS_ROOT_CAUSE


def test_partial_support_keeps_supported_and_lists_rejected() -> None:
    bad = Claim(
        claim_type=ClaimType.RECENT_DEPLOYMENT,
        statement="bad deploy",
        evidence_ids=["deployment:99999999"],
        deployment_id="99999999",
    )
    result = _run(_output(_claim(), bad, confidence=0.8))
    assert len(result.claims) == 1
    assert len(result.rejected_claims) == 1
    assert result.confidence == 0.4


def test_narrative_is_marked_unverified() -> None:
    """D5: the validated claims never validate the free-text narrative."""
    assert _run(_output()).narrative_unverified is True


def test_supported_claim_statement_with_unsupported_cause_is_not_copied() -> None:
    """D5: root_cause comes from validated fields, never claim.statement text."""
    claim = _claim(
        statement=(
            "CPU rose 150% because an unsupported traffic increase caused it"
        )
    )
    result = _run(_output(claim))
    assert len(result.claims) == 1
    assert "traffic increase" not in result.root_cause.lower()
    assert "CPU saturation" not in result.root_cause
    assert "cpu_percent" in result.root_cause
    assert "150.00%" in result.root_cause
    assert "38.00" in result.root_cause
    assert "95.00" in result.root_cause


# --- P7-3: ten genuinely varied outputs -------------------------------------


def _varied_outputs() -> list[tuple[AnalysisOutput, str | None]]:
    return [
        (_output(), None),
        (_output(_claim(evidence_ids=[])), "no_evidence_cited"),
        (_output(_claim(evidence_ids=["metric:999"])), "unknown_evidence_id"),
        (_output(_claim(metric=None)), "unknown_claim_target"),
        (
            _output(
                Claim(
                    claim_type=ClaimType.RECENT_DEPLOYMENT,
                    statement="deploy",
                    evidence_ids=["deployment:99999999"],
                    deployment_id="99999999",
                )
            ),
            "no_recent_deployment",
        ),
        (
            _output(
                Claim(
                    claim_type=ClaimType.MATCHES_PAST_INCIDENT,
                    statement="seen before",
                    evidence_ids=[
                        "incident:44444444-4444-4444-4444-444444444444"
                    ],
                    incident_id="55555555-5555-5555-5555-555555555555",
                )
            ),
            "no_matching_past_incident",
        ),
        (_output(_claim(claim_type=ClaimType.METRIC_DROP, direction="decrease")),
         "insufficient_deviation"),
        (_output(_claim(), confidence=0.5), None),
        (
            _output(_claim(evidence_ids=["metric:999", "metric:998"])),
            "unknown_evidence_id",
        ),
        (_output(_claim(), _claim(evidence_ids=[])), "no_evidence_cited"),
    ]


def test_ten_scripted_outputs_report_rejection_rate() -> None:
    """Blueprint week-5 exit criterion: measure the rejection rate, no target."""
    bundle = make_bundle(
        snapshots=[
            make_metric(
                deviations_pct={
                    "cpu_percent": 150.0,
                    "memory_percent": 0.0,
                    "error_rate": 0.0,
                    "api_latency_ms": 0.0,
                },
                snapshot_id=1,
            )
        ],
        similar_past=[make_past_incident()],
    )
    reasons: list[str] = []
    runs = 0
    for output, _expected in _varied_outputs():
        result = apply_guard(
            bundle, output, anomaly_type="cpu_spike", severity="high"
        )
        runs += 1
        reasons.extend(r.reason.value for r in result.rejected_claims)
    # 10 distinct runs, at least one rejection, several distinct reasons.
    assert runs == 10
    assert len(reasons) >= 5
    assert len(set(reasons)) >= 4
    assert "unknown_evidence_id" in reasons
    assert "no_matching_past_incident" in reasons
    print(
        f"rejections: {len(reasons)} over {runs} runs; "
        f"reasons={sorted(set(reasons))}"
    )


def test_validate_claims_splits_supported_and_rejected() -> None:
    bad = _claim(evidence_ids=["metric:999"])
    supported, rejected = validate_claims(make_bundle(), [_claim(), bad], THRESHOLD)
    assert len(supported) == 1
    assert len(rejected) == 1
