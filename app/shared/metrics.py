"""Prometheus custom metrics (Blueprint v2 Phase 9, Rule R-84).

Six custom application metrics, exposed at GET /metrics.
Zero series are created at init so panels show data, not empty.
"""

import os
from typing import Any, Optional

from prometheus_client import REGISTRY, Counter, Histogram

from app.shared.logging import logger


def _existing(name: str) -> Optional[Any]:
    return REGISTRY._names_to_collectors.get(name)  # type: ignore[attr-defined]


METRICS_INGESTED = _existing("sentinelai_metrics_ingested_total") or Counter(
    "sentinelai_metrics_ingested_total",
    "Metric snapshots ingested",
    ["service"],
)
ANOMALIES_DETECTED = _existing(
    "sentinelai_anomalies_detected_total"
) or Counter(
    "sentinelai_anomalies_detected_total",
    "Anomalous snapshots flagged by Isolation Forest",
    ["service"],
)
INCIDENTS_TOTAL = _existing("sentinelai_incidents_total") or Counter(
    "sentinelai_incidents_total",
    "Incidents confirmed",
    ["status", "severity"],
)
DEPLOYMENTS_SCORED = _existing(
    "sentinelai_deployments_scored_total"
) or Counter(
    "sentinelai_deployments_scored_total",
    "Deployments scored by XGBoost",
    ["risk_bucket"],
)
LLM_CALL_DURATION = _existing(
    "sentinelai_llm_call_duration_seconds"
) or Histogram(
    "sentinelai_llm_call_duration_seconds",
    "LLM call latency in seconds",
    ["stage", "success"],
    buckets=(0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
)
HEALING_ACTIONS = _existing("sentinelai_healing_actions_total") or Counter(
    "sentinelai_healing_actions_total",
    "Self-healing gate evaluations (Phase 8)",
    ["action", "executed", "success"],
)


def init_zero_counters() -> None:
    METRICS_INGESTED.labels(service="unknown")
    ANOMALIES_DETECTED.labels(service="unknown")
    INCIDENTS_TOTAL.labels(status="open", severity="unknown")
    DEPLOYMENTS_SCORED.labels(risk_bucket="unknown")
    HEALING_ACTIONS.labels(action="unknown", executed="false", success="none")
    logger.info("metrics.initialised", count=6)


def record_metric_ingested(service: str) -> None:
    try:
        METRICS_INGESTED.labels(service=service).inc()
    except Exception:  # noqa: BLE001
        logger.warn("metrics.ingested_failed", service=service)


def record_anomaly(service: str) -> None:
    try:
        ANOMALIES_DETECTED.labels(service=service).inc()
    except Exception:  # noqa: BLE001
        logger.warn("metrics.anomaly_failed", service=service)


def record_incident(status: str, severity: str) -> None:
    try:
        INCIDENTS_TOTAL.labels(status=status, severity=severity).inc()
    except Exception:  # noqa: BLE001
        logger.warn("metrics.incident_failed", status=status)


def risk_bucket(score: float) -> str:
    if score < 30:
        return "low"
    if score < 70:
        return "medium"
    return "high"


def record_deployment_scored(score: float) -> None:
    try:
        DEPLOYMENTS_SCORED.labels(risk_bucket=risk_bucket(score)).inc()
    except Exception:  # noqa: BLE001
        logger.warn("metrics.deployment_failed")


def record_llm_call(
    stage: str, success: bool, duration_seconds: float
) -> None:
    try:
        LLM_CALL_DURATION.labels(
            stage=stage, success=str(success).lower()
        ).observe(max(0.0, duration_seconds))
    except Exception:  # noqa: BLE001
        logger.warn("metrics.llm_failed", stage=stage)


def scrape_latest() -> bytes:
    """Renders the exposition, merging every process when enabled.

    Prometheus counters live in process memory by default, so a metric
    incremented in the Celery worker is invisible to a scrape of the API.
    With PROMETHEUS_MULTIPROC_DIR set (compose: a shared volume mounted in
    both containers), prometheus_client writes each process's values to
    mmap files and this collector merges them into one scrape.
    """
    from prometheus_client import CollectorRegistry, generate_latest

    init_zero_counters()
    directory = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if not directory:
        return bytes(generate_latest())
    from prometheus_client import ProcessCollector
    from prometheus_client.multiprocess import MultiProcessCollector

    registry = CollectorRegistry()
    # Infrastructure health: this API process's own CPU and memory. In the
    # default registry these come for free; a custom registry needs it added.
    ProcessCollector(registry=registry)
    MultiProcessCollector(registry, path=directory)
    return bytes(generate_latest(registry))


def record_healing(
    action: str, executed: bool, success: Optional[bool]
) -> None:
    try:
        HEALING_ACTIONS.labels(
            action=action,
            executed=str(executed).lower(),
            success="none" if success is None else str(success).lower(),
        ).inc()
    except Exception:  # noqa: BLE001
        logger.warn("metrics.healing_failed", action=action)
