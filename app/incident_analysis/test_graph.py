"""Tests for graph.py / graph_state.py (Rule R-44, R-45, R-102)."""

import time

from app.incident_analysis.graph import (
    build_analysis_graph,
    deterministic_classification,
    run_incident_graph,
)
from app.incident_analysis.graph_state import GraphDeps
from app.incident_analysis.test_support import (
    COORDINATOR_JSON,
    HALLUCINATING_ANALYSIS_JSON,
    VALID_ANALYSIS_JSON,
    FakeLlm,
    make_bundle,
)


def _deps(fake_llm: FakeLlm, bundle, repository=None) -> GraphDeps:
    return GraphDeps(
        llm=fake_llm,
        deadline=time.monotonic() + 60.0,
        repository=repository,
    )


def test_coordinator_to_guard_transitions() -> None:
    bundle = make_bundle()
    fake = FakeLlm(responses=[COORDINATOR_JSON, VALID_ANALYSIS_JSON])
    deps = _deps(fake, bundle)
    result, timed_out = run_incident_graph(deps, bundle=bundle, incident_id=None)
    assert timed_out is False
    assert result is not None
    assert len(fake.calls) >= 2
    stages = fake.stages()
    assert "coordinator" in stages
    assert "analyzing" in stages
    # The fixture's claims cite `metric:1`, the id the prompt sample shows,
    # so a correct Guard must keep exactly that claim (P7-1 acceptance).
    assert len(result.claims) == 1
    assert result.rejected_claims == []
    assert result.confidence > 0.0


def test_hallucinating_analysis_is_rejected_by_the_guard() -> None:
    bundle = make_bundle()
    fake = FakeLlm(responses=[COORDINATOR_JSON, HALLUCINATING_ANALYSIS_JSON])
    result, timed_out = run_incident_graph(
        _deps(fake, bundle), bundle=bundle, incident_id=None
    )
    assert timed_out is False
    assert result is not None
    # The fixture makes three claims: one real CPU spike, one invented
    # memory spike (no memory deviation) and one deploy that does not
    # exist. Exactly one survives.
    assert len(result.claims) == 1
    assert len(result.rejected_claims) == 2
    # 0.95 (the model's own confidence) x 1/3 supported, rounded to 4 dp.
    assert result.confidence == 0.3167


def test_failure_path_falls_back_to_rule_based() -> None:
    bundle = make_bundle()
    fake = FakeLlm(error=RuntimeError("boom"))
    deps = _deps(fake, bundle)
    result, timed_out = run_incident_graph(deps, bundle=bundle, incident_id=None)
    # A raised LLM error is an unexpected pipeline failure: the fallback
    # result is returned AND the timeout/failure flag is set. Asserting
    # both is what makes this test able to fail.
    assert result is not None
    assert result.source.value == "rule_based"
    assert timed_out is True


def test_timeout_path_returns_rule_based() -> None:
    bundle = make_bundle()
    fake = FakeLlm(
        responses=[COORDINATOR_JSON, VALID_ANALYSIS_JSON], delay_seconds=10.0
    )
    deps = GraphDeps(llm=fake, deadline=time.monotonic() + 0.01, repository=None)
    result, timed_out = run_incident_graph(deps, bundle=bundle, incident_id=None)
    assert timed_out is True
    assert result is not None


def test_deterministic_classification_returns_output() -> None:
    bundle = make_bundle()
    out = deterministic_classification(bundle)
    assert out.anomaly_type is not None
    assert out.severity is not None


def test_build_graph_compiles() -> None:
    bundle = make_bundle()
    fake = FakeLlm(responses=[])
    deps = _deps(fake, bundle)
    graph = build_analysis_graph(deps)
    assert graph is not None
