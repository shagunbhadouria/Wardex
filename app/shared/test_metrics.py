"""Tests for Prometheus metrics (Rule R-44, Phase 9, P9-2).

Each of the six metrics is asserted to increment from the code path that
owns it, not only that the name exists in the registry.
"""

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from sqlalchemy.orm import Session

from app.deployment_risk.models import Deployment
from app.deployment_risk.tasks import score_deployment
from app.healing.service import evaluate_and_execute
from app.healing.tasks import _check
from app.incident_analysis.detection import _create_and_dispatch_incident
from app.incident_analysis.llm_client import LlmClient
from app.incident_analysis.models import Incident
from app.incident_analysis.repository import IncidentRepository
from app.ingestion.repository import MetricSnapshotRepository
from app.ingestion.service import MetricSnapshotService
from app.ingestion.tasks import _handle_confirmed_anomaly
from app.main import app
from app.services.repository import ServiceRepository
from app.shared import metrics as m

client = TestClient(app)


def _val(name: str, labels: dict) -> float:
    return float(REGISTRY.get_sample_value(name, labels) or 0.0)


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


def test_ingest_path_increments_metrics_ingested(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"metric-ingest-{uuid4()}", environment="production"
    )
    labels = {"service": svc.name}
    before = _val("sentinelai_metrics_ingested_total", labels)
    with patch("app.ingestion.service.dispatch_task"):
        MetricSnapshotService(db_session).ingest(
            service_id=svc.id,  # type: ignore[arg-type]
            cpu_percent=10.0,
            memory_percent=20.0,
            error_rate=0.01,
            api_latency_ms=50.0,
            request_count=3,
        )
    assert _val("sentinelai_metrics_ingested_total", labels) == before + 1


def test_confirmed_anomaly_increments_anomalies_detected(
    db_session: Session,
) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"metric-anomaly-{uuid4()}", environment="production"
    )
    snapshot = MetricSnapshotRepository(db_session).create(
        service_id=svc.id,  # type: ignore[arg-type]
        cpu_percent=99.0,
        memory_percent=20.0,
        error_rate=0.5,
        api_latency_ms=900.0,
    )
    labels = {"service": svc.name}
    before = _val("sentinelai_anomalies_detected_total", labels)
    with patch("app.ingestion.tasks.publish_event"):
        _handle_confirmed_anomaly(db_session, snapshot, -0.7)
    assert _val("sentinelai_anomalies_detected_total", labels) == before + 1


def test_incident_creation_increments_incidents_total(
    db_session: Session,
) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"metric-incident-{uuid4()}", environment="production"
    )
    snapshot = MetricSnapshotRepository(db_session).create(
        service_id=svc.id,  # type: ignore[arg-type]
        cpu_percent=99.0,
        memory_percent=20.0,
        error_rate=0.5,
        api_latency_ms=900.0,
    )
    labels = {"status": "open", "severity": "high"}
    before = _val("sentinelai_incidents_total", labels)
    with patch("app.incident_analysis.detection.dispatch_task"):
        _create_and_dispatch_incident(
            db_session,
            IncidentRepository(db_session),
            snapshot,
            str(svc.name),
            datetime.now(timezone.utc),
            "cpu_spike",
            "high",
            {"service_id": str(svc.id)},
        )
    assert _val("sentinelai_incidents_total", labels) == before + 1


def test_score_deployment_increments_deployments_scored(
    db_session: Session,
) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"metric-deploy-{uuid4()}", environment="production"
    )
    deployment = Deployment(
        service_id=svc.id,  # type: ignore[arg-type]
        commit_sha="e" * 40,
        author_github="metric-dev",
        deployed_at=datetime.now(timezone.utc),
        lines_changed=200,
        files_changed=5,
        pr_review_count=1,
        deploy_hour=23,
        day_of_week=6,
        author_incident_rate=0.3,
    )
    db_session.add(deployment)
    db_session.flush()
    scorer = MagicMock()
    scorer.score.return_value = (78.5, {"top_features": []})
    labels = {"risk_bucket": "high"}
    before = _val("sentinelai_deployments_scored_total", labels)
    with patch(
        "app.deployment_risk.tasks.SessionLocal", return_value=db_session
    ):
        with patch.object(db_session, "close", lambda: None):
            with patch(
                "app.deployment_risk.tasks.get_scorer", return_value=scorer
            ):
                score_deployment.run(str(deployment.id))
    assert _val("sentinelai_deployments_scored_total", labels) == before + 1


def test_llm_attempt_log_increments_llm_histogram(db_session: Session) -> None:
    labels = {"stage": "metric-test", "success": "true"}
    before = _val("sentinelai_llm_call_duration_seconds_count", labels)
    LlmClient(db_session)._write_log(
        stage="metric-test",
        incident_id=None,
        model="test-model",
        prompt_tokens=5,
        completion_tokens=5,
        latency_ms=250,
        success=True,
        error_message=None,
    )
    assert _val("sentinelai_llm_call_duration_seconds_count", labels) == (
        before + 1
    )


def test_healing_attempt_and_verdict_increment_healing_counter(
    db_session: Session,
) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"metric-heal-{uuid4()}", environment="production"
    )
    blocked = Incident(
        service_id=svc.id,  # type: ignore[arg-type]
        severity="high",
        anomaly_type="cpu_spike",
        confidence_score=0.2,
        remediation_action="container_restart",
        status="diagnosed",
    )
    db_session.add(blocked)
    db_session.flush()
    attempt = {
        "action": "container_restart",
        "executed": "false",
        "success": "none",
    }
    before_attempt = _val("sentinelai_healing_actions_total", attempt)
    with patch("app.healing.service.publish_event"):
        evaluate_and_execute(
            db_session, incident=blocked, service_name="api"
        )
    assert (
        _val("sentinelai_healing_actions_total", attempt) == before_attempt + 1
    )

    executed = Incident(
        service_id=svc.id,  # type: ignore[arg-type]
        severity="high",
        anomaly_type="cpu_spike",
        confidence_score=0.9,
        remediation_action="alert_escalation",
        status="diagnosed",
    )
    db_session.add(executed)
    db_session.flush()
    from app.healing.models import Remediation

    row = Remediation(
        incident_id=executed.id,
        action_type="alert_escalation",
        gate1_passed=True,
        gate2_passed=True,
        gate3_passed=True,
    )
    row.executed = True  # type: ignore[assignment]
    db_session.add(row)
    MetricSnapshotRepository(db_session).create(
        service_id=svc.id,  # type: ignore[arg-type]
        cpu_percent=15.0,
        memory_percent=20.0,
        error_rate=0.01,
        api_latency_ms=80.0,
    )
    db_session.flush()
    verdict = {
        "action": "alert_escalation",
        "executed": "true",
        "success": "true",
    }
    before_verdict = _val("sentinelai_healing_actions_total", verdict)
    _check(db_session, None, str(row.id))
    assert (
        _val("sentinelai_healing_actions_total", verdict) == before_verdict + 1
    )


def test_worker_metric_is_visible_to_the_api_scrape(tmp_path: Path) -> None:
    """P9-1: an increment in another process (the worker) shows at /metrics.

    Each step runs in a fresh interpreter because prometheus_client chooses
    its multiprocess mode at import time from PROMETHEUS_MULTIPROC_DIR.
    """
    env = {
        **os.environ,
        "PROMETHEUS_MULTIPROC_DIR": str(tmp_path),
    }
    writer = (
        "from app.shared import metrics as m; "
        "m.record_anomaly('worker-svc')"
    )
    subprocess.run(
        [sys.executable, "-c", writer],
        env=env,
        cwd=os.getcwd(),
        check=True,
    )
    reader = (
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "body = TestClient(app).get('/metrics').text\n"
        "assert (\n"
        "    'sentinelai_anomalies_detected_total{service=\"worker-svc\"} 1.0'\n"
        "    in body\n"
        "), body\n"
        "assert 'process_resident_memory_bytes' in body\n"
        "assert 'process_cpu_seconds_total' in body\n"
    )
    subprocess.run(
        [sys.executable, "-c", reader],
        env=env,
        cwd=os.getcwd(),
        check=True,
    )


def test_risk_bucket_thresholds() -> None:
    assert m.risk_bucket(10) == "low"
    assert m.risk_bucket(50) == "medium"
    assert m.risk_bucket(90) == "high"
