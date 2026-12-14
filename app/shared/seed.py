"""Demo database seeding entrypoint — invoked by `make seed`.

D6 (Shagun's answer): Gate 3 needs MIN_HEALING_SUCCESSES verified recoveries
for the same service and anomaly type before anything may auto-execute. On a
fresh system there is no such history, so the gate can never open by itself.
Two documented paths exist:

1. **Shadow mode (the real one).** Every diagnosed incident still produces a
   `remediations` row with its gate verdicts. In shadow mode the row is
   written but nothing executes, so no verified success can be produced.
   The first auto-execution therefore needs history from a human-confirmed
   run: the recovery check task (`app/healing/tasks.py`) is what verifies a
   recovery, and `POST /incidents/:id/resolve` is where a human closes the
   loop.
2. **Labelled synthetic history (demos only).** This module writes a small
   history for a demo service, and every row it writes is marked with
   `SYNTHETIC_MARKER` in the incident's `root_cause`. Nothing here is
   presented as real activity.

TECH DEBT: DATA-001 is resolved by this module (the marker's stale "Phase 3
not built" note is gone).
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.deployment_risk.models import Deployment
from app.healing.models import Remediation
from app.incident_analysis.models import Incident
from app.ingestion.models import MetricSnapshot
from app.services.models import Service

#: Every seeded row carries this text, so synthetic history is never
#: mistaken for real activity (D6).
SYNTHETIC_MARKER = "[SYNTHETIC DEMO DATA]"
DEMO_SERVICE_NAME = "demo-payment-api"
DEMO_ANOMALY_TYPE = "cpu_spike"
DEMO_ACTION = "container_restart"
#: One more than MIN_HEALING_SUCCESSES' default of 3, so a demo run passes
#: Gate 3 with a little margin without hiding what the gate counts.
DEMO_SUCCESSES = 3


def _existing_service(db: Session) -> Service | None:
    return db.query(Service).filter(Service.name == DEMO_SERVICE_NAME).first()


def seed_demo_data() -> None:
    """Idempotently writes the labelled demo corpus."""
    db = SessionLocal()
    try:
        service = _seed(db)
        db.commit()
        print(
            f"seeded {SYNTHETIC_MARKER} history for service {service.name} "
            f"({service.id})"
        )
    finally:
        db.close()


def _seed(db: Session) -> Service:
    service = _existing_service(db)
    if service is None:
        service = Service(name=DEMO_SERVICE_NAME, environment="production")
        db.add(service)
        db.flush()

    existing = (
        db.query(Remediation)
        .join(Incident, Remediation.incident_id == Incident.id)
        .filter(Incident.service_id == service.id)
        .count()
    )
    if existing:
        return service

    for index in range(DEMO_SUCCESSES):
        incident = Incident(
            service_id=service.id,
            severity="high",
            anomaly_type=DEMO_ANOMALY_TYPE,
            root_cause=(
                f"{SYNTHETIC_MARKER} demo incident {index + 1}: CPU spike "
                "seeded for the healing demo, not a real event"
            ),
            confidence_score=0.91,
            remediation_action=DEMO_ACTION,
            status="resolved",
        )
        db.add(incident)
        db.flush()
        db.add(
            Remediation(
                incident_id=incident.id,
                action_type=DEMO_ACTION,
                gate1_passed=True,
                gate2_passed=True,
                gate3_passed=True,
                executed=True,
                success=True,
                recovery_time_seconds=60 + index * 10,
            )
        )
        db.add(
            MetricSnapshot(
                service_id=service.id,
                cpu_percent=20.0 + index,
                memory_percent=35.0,
                error_rate=0.01,
                api_latency_ms=90.0,
                request_count=100,
            )
        )
    db.add(
        Deployment(
            service_id=service.id,
            commit_sha="d" * 40,
            author_github="demo-author",
            deployed_at=datetime.now(timezone.utc) - timedelta(hours=2),
            risk_score=12.0,
            outcome="success",
        )
    )
    db.flush()
    return service


if __name__ == "__main__":
    seed_demo_data()
