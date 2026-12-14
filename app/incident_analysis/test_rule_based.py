"""Tests for rule_based.py (Rule R-44, R-45, R-95)."""

from app.incident_analysis.rule_based import analyse_with_rules, rule_based_result
from app.incident_analysis.test_support import (
    make_bundle,
    make_deployment,
    make_past_incident,
)


def test_rule_based_produces_diagnosis() -> None:
    bundle = make_bundle()
    result = rule_based_result(bundle)
    assert result is not None
    assert result.source.value == "rule_based"
    assert result.root_cause


def test_analyse_with_rules_returns_output() -> None:
    bundle = make_bundle(
        deployments=[make_deployment()],
        similar_past=[make_past_incident()],
    )
    output = analyse_with_rules(bundle)
    assert output.claims
    assert 0.0 <= output.confidence <= 1.0
