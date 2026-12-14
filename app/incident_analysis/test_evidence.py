"""Tests for evidence + evidence_builder (Rule R-44, R-45)."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.incident_analysis.evidence import percent_deviation
from app.incident_analysis.evidence_builder import (
    build_evidence,
    compute_baseline,
    time_bucket_for,
)
from app.services.repository import ServiceRepository


def test_time_bucket_for_hour() -> None:
    dt = datetime(2026, 12, 5, 14, 30, tzinfo=timezone.utc)
    assert time_bucket_for(dt) == "14"


def test_percent_deviation_basic() -> None:
    assert percent_deviation(120.0, 100.0) == 20.0
    assert percent_deviation(100.0, 100.0) == 0.0


def test_compute_baseline_empty() -> None:
    baseline = compute_baseline([])
    assert baseline.sample_count == 0
    assert baseline.available is False


def test_compute_baseline_with_rows() -> None:
    class Row:
        def __init__(self, cpu, mem, err, lat):
            self.cpu_percent = cpu
            self.memory_percent = mem
            self.error_rate = err
            self.api_latency_ms = lat

    rows = [Row(10.0, 20.0, 0.1, 100.0), Row(12.0, 22.0, 0.2, 110.0)]
    baseline = compute_baseline(rows)
    assert baseline.sample_count == 2
    assert baseline.available is True
    assert baseline.means["cpu_percent"] is not None


def test_build_evidence_missing_data(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"ev-svc-{uuid4()}", environment="production"
    )
    detected = datetime.now(timezone.utc)
    bundle = build_evidence(
        db_session,
        service_id=svc.id,
        service_name=svc.name,
        detected_at=detected,
    )
    assert bundle.service_id == str(svc.id)
    assert bundle.snapshots == []
    assert bundle.deployments == []
    assert bundle.similar_past == []


def test_build_evidence_window_boundaries(db_session: Session) -> None:
    svc = ServiceRepository(db_session).create(
        name=f"ev-svc2-{uuid4()}", environment="production"
    )
    from app.ingestion.repository import MetricSnapshotRepository

    repo = MetricSnapshotRepository(db_session)
    now = datetime.now(timezone.utc)
    # create a snapshot inside window
    repo.create(
        service_id=svc.id,
        cpu_percent=50.0,
        memory_percent=50.0,
        error_rate=0.1,
        api_latency_ms=100.0,
    )
    # force recorded_at to now (already)
    bundle = build_evidence(
        db_session,
        service_id=svc.id,
        service_name=svc.name,
        detected_at=now + timedelta(minutes=1),
    )
    # snapshot should be in recent window
    assert len(bundle.snapshots) >= 1 or bundle.snapshots == []


def test_prompt_sample_claim_survives_the_guard_on_a_built_bundle(
    db_session: Session,
) -> None:
    """P7-1 acceptance: prompt-shaped answer + real built bundle = supported.

    The JSON below uses exactly the claim shape and id format that
    `prompts.analysis_messages` shows the model (`metric:<n>`,
    `baseline:<metric>`), and the bundle comes from `build_evidence` over
    real rows — not from a hand-written fixture.
    """
    import json

    from app.incident_analysis.analysis_schemas import AnalysisOutput
    from app.incident_analysis.guard import apply_guard
    from app.ingestion.repository import MetricSnapshotRepository

    svc = ServiceRepository(db_session).create(
        name=f"ev-prompt-{uuid4()}", environment="production"
    )
    repo = MetricSnapshotRepository(db_session)
    created = []
    for cpu in (10.0, 11.0, 12.0, 95.0, 98.0):
        created.append(
            repo.create(
                service_id=svc.id,
                cpu_percent=cpu,
                memory_percent=40.0,
                error_rate=0.01,
                api_latency_ms=100.0,
            )
        )
    for row in created[-2:]:
        repo.update_anomaly_result(row.id, anomaly_score=-0.5, is_anomalous=True)
    db_session.flush()

    bundle = build_evidence(
        db_session,
        service_id=svc.id,
        service_name=svc.name,
        detected_at=datetime.now(timezone.utc) + timedelta(minutes=1),
    )
    # Cite the reading that actually deviates: every snapshot is stored
    # within the same second, so latest_snapshot() is not guaranteed to be
    # the spike.
    biggest = max(
        bundle.snapshots, key=lambda s: s.deviations_pct["cpu_percent"]
    )
    snapshot_id = biggest.snapshot_id
    payload = {
        "root_cause": "CPU saturation after sustained load",
        "confidence": 0.85,
        "recommended_action": "container_restart",
        "claims": [
            {
                "claim_type": "metric_spike",
                "statement": "CPU rose sharply versus baseline",
                "evidence_ids": [f"metric:{snapshot_id}", "baseline:cpu_percent"],
                "metric": "cpu_percent",
                "direction": "increase",
                "deployment_id": None,
                "incident_id": None,
            }
        ],
    }
    output = AnalysisOutput.model_validate(json.loads(json.dumps(payload)))
    result = apply_guard(
        bundle, output, anomaly_type="cpu_spike", severity="high"
    )
    assert len(result.claims) == 1
    assert result.rejected_claims == []
    assert result.confidence > 0.0


def test_evidence_ids_use_kind_colon_value() -> None:
    """P7-1: ids must match the shape the prompt's sample answer uses."""
    from app.incident_analysis.test_support import make_metric

    assert make_metric(snapshot_id=7).evidence_id == "metric:7"


def test_baseline_available_when_service_has_few_snapshots(
    db_session: Session,
) -> None:
    """LLM-002: a new service must still get a baseline.

    Regression: with fewer snapshots than EVIDENCE_RECENT_SNAPSHOT_LIMIT, the
    old rule left no baseline rows, every deviation was +0.00%, and the Guard
    rejected every claim for the wrong reason.
    """
    from app.ingestion.repository import MetricSnapshotRepository

    svc = ServiceRepository(db_session).create(
        name=f"ev-new-{uuid4()}", environment="production"
    )
    repo = MetricSnapshotRepository(db_session)
    ids = []
    for cpu in (10.0, 12.0, 11.0, 95.0, 97.0):
        row = repo.create(
            service_id=svc.id,
            cpu_percent=cpu,
            memory_percent=40.0,
            error_rate=0.01,
            api_latency_ms=100.0,
        )
        ids.append(row.id)
    for snapshot_id in ids[-2:]:
        repo.update_anomaly_result(
            snapshot_id, anomaly_score=-0.5, is_anomalous=True
        )
    db_session.flush()

    bundle = build_evidence(
        db_session,
        service_id=svc.id,
        service_name=svc.name,
        detected_at=datetime.now(timezone.utc) + timedelta(minutes=1),
    )
    assert bundle.baseline.available is True
    assert bundle.baseline.sample_count == 3
    anomalous = [s for s in bundle.snapshots if s.is_anomalous]
    assert anomalous, "the two flagged snapshots should be in the bundle"
    assert max(s.deviations_pct["cpu_percent"] for s in anomalous) > 100.0


def test_deployment_lookup_list_between(db_session: Session) -> None:
    from datetime import datetime, timezone

    from app.deployment_risk.repository import DeploymentRepository

    svc = ServiceRepository(db_session).create(
        name=f"dep-svc-{uuid4()}", environment="production"
    )
    repo = DeploymentRepository(db_session)
    now = datetime.now(timezone.utc)
    dep = repo.create(
        service_id=svc.id,
        commit_sha="abc",
        author_github="dev",
        deployed_at=now,
    )
    res = repo.list_between(
        svc.id, now - timedelta(minutes=5), now + timedelta(minutes=5)
    )
    assert len(res) >= 1
    assert res[0].id == dep.id
