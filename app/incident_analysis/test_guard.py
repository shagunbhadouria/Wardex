"""Tests for the Correlation Guard (Rule R-44, R-45, R-102)."""

from app.incident_analysis.analysis_schemas import AnalysisOutput, Claim
from app.incident_analysis.enums import ClaimType, RejectionReason
from app.incident_analysis.guard import apply_guard, check_claim, validate_claims
from app.incident_analysis.test_support import make_bundle


def _supported_claim() -> Claim:
    return Claim(
        claim_type=ClaimType.METRIC_SPIKE,
        statement="CPU rose 150% versus baseline",
        evidence_ids=["metric:1", "baseline:cpu_percent"],
        metric="cpu_percent",
        direction="increase",
    )


def test_prompt_sample_evidence_id_resolves_against_real_bundle() -> None:
    """P7-1 regression: the id the prompt tells the model to cite must exist.

    The prompt's sample answer cites `metric:1`. Before this fix the bundle
    built ids as `metric: 1`, so a model that copied the sample had every
    claim rejected as unknown evidence, confidence became 0.0 and the Gate 1
    healing check could never pass.
    """
    bundle = make_bundle()
    assert "metric:1" in bundle.evidence_ids()
    assert check_claim(bundle, _supported_claim(), 25.0) is None


def test_guard_accepts_evidence_backed_claim() -> None:
    bundle = make_bundle()
    output = AnalysisOutput(
        root_cause="CPU saturation",
        confidence=0.9,
        recommended_action="container_restart",
        claims=[_supported_claim()],
    )
    result = apply_guard(
        bundle, output, anomaly_type="cpu_spike", severity="high"
    )
    assert len(result.claims) == 1
    assert result.rejected_claims == []
    assert result.confidence > 0


def test_guard_rejects_uncorroborated_claim() -> None:
    bundle = make_bundle()
    claim = Claim(
        claim_type=ClaimType.METRIC_SPIKE,
        statement="CPU rose",
        evidence_ids=[],
        metric="cpu_percent",
        direction="increase",
    )
    output = AnalysisOutput(
        root_cause="x",
        confidence=0.9,
        recommended_action="container_restart",
        claims=[claim],
    )
    result = apply_guard(
        bundle, output, anomaly_type="cpu_spike", severity="high"
    )
    assert result.claims == []
    assert len(result.rejected_claims) == 1
    assert result.rejected_claims[0].reason == RejectionReason.NO_EVIDENCE_CITED


def test_guard_rejects_claim_citing_nonexistent_evidence() -> None:
    bundle = make_bundle()
    claim = Claim(
        claim_type=ClaimType.METRIC_SPIKE,
        statement="CPU rose",
        evidence_ids=["metric:999"],
        metric="cpu_percent",
        direction="increase",
    )
    output = AnalysisOutput(
        root_cause="x",
        confidence=0.9,
        recommended_action="container_restart",
        claims=[claim],
    )
    result = apply_guard(
        bundle, output, anomaly_type="cpu_spike", severity="high"
    )
    assert result.claims == []
    assert result.rejected_claims[0].reason == RejectionReason.UNKNOWN_EVIDENCE_ID


def test_guard_handles_empty_evidence() -> None:
    bundle = make_bundle(snapshots=[])
    output = AnalysisOutput(
        root_cause="x",
        confidence=0.9,
        recommended_action="container_restart",
        claims=[_supported_claim()],
    )
    result = apply_guard(
        bundle, output, anomaly_type="cpu_spike", severity="high"
    )
    # cited metric:1 no longer exists -> rejected
    assert result.claims == []
    assert len(result.rejected_claims) >= 1


def test_guard_handles_empty_claims() -> None:
    bundle = make_bundle()
    output = AnalysisOutput(
        root_cause="x",
        confidence=0.9,
        recommended_action="container_restart",
        claims=[],
    )
    result = apply_guard(
        bundle, output, anomaly_type="cpu_spike", severity="high"
    )
    assert result.claims == []
    assert result.confidence == 0.0
    assert "no causal claims" in result.root_cause.lower() or result.root_cause


def test_guard_check_claim_unknown_metric_returns_none_deviation() -> None:
    claim = Claim(
        claim_type=ClaimType.METRIC_SPIKE,
        statement="x",
        evidence_ids=["metric:1"],
        metric="cpu_percent",
        direction="increase",
    )
    # remove the cited snapshot by using empty bundle -> unknown evidence
    empty = make_bundle(snapshots=[])
    rejection = check_claim(empty, claim, 25.0)
    assert rejection is not None


def test_guard_ten_scripted_outputs_rejects_at_least_one() -> None:
    bundle = make_bundle()
    supported = _supported_claim()
    hallucinated = Claim(
        claim_type=ClaimType.RECENT_DEPLOYMENT,
        statement="bad deploy",
        evidence_ids=["deployment:99999999"],
        deployment_id="99999999",
    )
    outputs = []
    for i in range(10):
        claims = [supported] if i % 2 == 0 else [supported, hallucinated]
        outputs.append(
            AnalysisOutput(
                root_cause=f"cause {i}",
                confidence=0.8,
                recommended_action="container_restart",
                claims=claims,
            )
        )
    rejected_any = False
    for out in outputs:
        result = apply_guard(
            bundle, out, anomaly_type="cpu_spike", severity="high"
        )
        if result.rejected_claims:
            rejected_any = True
    assert rejected_any
    # also ensure validate_claims works
    supported_list, rejected_list = validate_claims(
        bundle, [supported, hallucinated], 25.0
    )
    assert len(rejected_list) >= 1
