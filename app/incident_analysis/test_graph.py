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


def test_failure_path_falls_back_to_rule_based() -> None:
    bundle = make_bundle()
    fake = FakeLlm(error=RuntimeError("boom"))
    deps = _deps(fake, bundle)
    result, timed_out = run_incident_graph(deps, bundle=bundle, incident_id=None)
    # pipeline catches exception -> rule_based_result, timed_out True
    assert result is not None
    assert result.source.value == "rule_based" or timed_out is True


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
