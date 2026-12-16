"""P8-7: diagnosis -> Guard confidence -> gates, in one flow.

Uses the real evidence builder, real PostgreSQL rows and the real Correction
Guard. The LLM is not called: the structured answer is the shape the prompt
shows the model (`metric:<id>`, `baseline:<metric>`), which is exactly what
P7-1 made resolvable.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.healing.gates import evaluate_gates
from app.healing.models import Remediation
from app.incident_analysis.analysis_schemas import AnalysisOutput
from app.incident_analysis.evidence_builder import build_evidence
from app.incident_analysis.guard import apply_guard
from app.incident_analysis.models import Incident
from app.ingestion.repository import MetricSnapshotRepository
from app.services.repository import ServiceRepository


def _bundle_with_incident(db_session: Session, name: str):
    svc = ServiceRepository(db_session).create(
        name=name, environment="production"
    )
    repo = MetricSnapshotRepository(db_session)
    rows = []
    for cpu in (10.0, 11.0, 12.0, 95.0, 98.0):
        rows.append(
            repo.create(
                service_id=svc.id,  # type: ignore[arg-type]
                cpu_percent=cpu,
                memory_percent=40.0,
                error_rate=0.01,
                api_latency_ms=100.0,
            )
        )
    for row in rows[-2:]:
        repo.update_anomaly_result(
            row.id, anomaly_score=-0.5, is_anomalous=True  # type: ignore[arg-type]
        )
    db_session.flush()
    bundle = build_evidence(
        db_session,
        service_id=svc.id,  # type: ignore[arg-type]
        service_name=svc.name,  # type: ignore[arg-type]
        detected_at=datetime.now(timezone.utc) + timedelta(minutes=1),
        anomaly_type="cpu_spike",
    )
    return svc, bundle


def test_diagnosis_confidence_opens_the_gates_end_to_end(
    db_session: Session,
) -> None:
    svc, bundle = _bundle_with_incident(db_session, f"e2e-{uuid4()}")
    spike = max(
        bundle.snapshots, key=lambda s: s.deviations_pct["cpu_percent"]
    )
    output = AnalysisOutput.model_validate(
        {
            "root_cause": "CPU saturated on this service",
            "confidence": 0.95,
            "recommended_action": "container_restart",
            "claims": [
                {
                    "claim_type": "metric_spike",
                    "statement": "CPU rose sharply against baseline",
                    "evidence_ids": [
                        f"metric:{spike.snapshot_id}",
                        "baseline:cpu_percent",
                    ],
                    "metric": "cpu_percent",
                    "direction": "increase",
                    "deployment_id": None,
                    "incident_id": None,
                }
            ],
        }
    )
    result = apply_guard(
        bundle, output, anomaly_type="cpu_spike", severity="high"
    )
    assert len(result.claims) == 1
    assert result.confidence > 0.82

    incident = Incident(
        service_id=svc.id,
        severity="high",
        anomaly_type="cpu_spike",
        root_cause=result.root_cause,
        confidence_score=result.confidence,
        remediation_action=result.recommended_action.value,
        status="diagnosed",
    )
    db_session.add(incident)
    db_session.flush()

    # Without verified history Gate 3 still blocks: the confidence alone is
    # never enough (that is the point of three gates).
    blocked = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert blocked.gate1_passed is True
    assert blocked.gate2_passed is True
    assert blocked.gate3_passed is False
    assert blocked.executed is False

    for _ in range(3):
        db_session.add(
            Remediation(
                incident_id=incident.id,
                action_type="container_restart",
                gate1_passed=True,
                gate2_passed=True,
                gate3_passed=True,
                executed=True,
                success=True,
            )
        )
    db_session.flush()

    opened = evaluate_gates(
        db_session, incident=incident, action_type="container_restart"
    )
    assert opened.gate3_passed is True
    assert opened.executed is True
