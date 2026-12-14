"""Tests for Prometheus metrics (Rule R-44, Phase 9)."""

from fastapi.testclient import TestClient

from app.main import app
from app.shared import metrics as m

client = TestClient(app)


def test_metrics_endpoint_exposes_six_custom_metrics() -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    body = response.text
    for name in (
        "sentinelai_metrics_ingested_total",
        "sentinelai_anomalies_detected_total",
        "sentinelai_incidents_total",
        "sentinelai_deployments_scored_total",
        "sentinelai_llm_call_duration_seconds",
        "sentinelai_healing_actions_total",
    ):
        assert name in body, name


def test_record_helpers_increment_counters() -> None:
    before = float(
        m.METRICS_INGESTED.labels(service="test-svc")._value.get()
    )
    m.record_metric_ingested("test-svc")
    after = float(m.METRICS_INGESTED.labels(service="test-svc")._value.get())
    assert after == before + 1


def test_risk_bucket_thresholds() -> None:
    assert m.risk_bucket(10) == "low"
    assert m.risk_bucket(50) == "medium"
    assert m.risk_bucket(90) == "high"


def test_record_llm_call_observes_histogram() -> None:
    m.record_llm_call("coordinator", True, 0.42)
    m.record_llm_call("analysis", False, 1.5)


def test_record_healing_labels() -> None:
    m.record_healing("container_restart", True, True)
    m.record_healing("container_restart", False, None)
