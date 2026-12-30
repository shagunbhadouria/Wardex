"""Celery task running the incident analysis pipeline (Phase 7, 5.6).

Same transport pattern as the Phase 5/6 tasks: re-read the row by id (Celery
messages are JSON), retry with configured backoff via
app.shared.celery_retry, acks_late so a worker crash requeues rather than
silently dropping an incident's one chance to be analysed.

Phase 7 only RECOMMENDS an action (`remediation_action`). Nothing is
executed here — self-healing is Phase 8 (R-69), and the recommendation is
already filtered through the Correlation Guard by the time it is stored.

Idempotency: re-running overwrites the incident's diagnosis fields and adds
new llm_call_log rows; it never creates a second incident (creation lives in
detection.py, one call site) and a resolved incident is left untouched
rather than silently reopened.
"""

import time
from typing import Any
from uuid import UUID

from celery import Task
from sqlalchemy.orm import Session

# Registered in the worker process before any FK resolution: the worker only
# imports what app.celery_app's `include=[...]` lists (this module), so every
# table these queries touch must be imported here — same root cause as the
# Phase 5/6 fixes documented in app.ingestion.tasks.
import app.deployment_risk.models  # noqa: F401,E402
import app.healing.service  # noqa: F401,E402  # Phase 8: healing gates + executor
import app.ingestion.models  # noqa: F401,E402
import app.services.models  # noqa: F401,E402
from app.celery_app import celery
from app.config import settings
from app.database import SessionLocal
from app.incident_analysis.enums import AnalysisStage, IncidentStatus
from app.incident_analysis.evidence_builder import build_evidence
from app.incident_analysis.graph import run_incident_graph
from app.incident_analysis.graph_state import GraphDeps
from app.incident_analysis.llm_client import LlmClient
from app.incident_analysis.repository import IncidentRepository
from app.services.repository import ServiceRepository
from app.shared.celery_retry import retry_or_fail
from app.shared.events import ANALYSIS_STATUS, INCIDENT_DIAGNOSED, publish_event
from app.shared.logging import logger


def _publish_terminal_stage(
    incident_id: str, stage: AnalysisStage, summary: str
) -> None:
    publish_event(
        ANALYSIS_STATUS,
        {"incident_id": incident_id, "stage": stage.value, "summary": summary},
    )


def _link_deployment_outcome(db: Session, incident: Any, result: Any) -> None:
    """P8-5: only a Guard-supported deployment claim may mark a deployment.

    The old rule blamed the most recent deployment within 24 hours for every
    incident, which corrupted `author_incident_rate` with deployments that
    had nothing to do with it. Now: no supported `recent_deployment` claim,
    no `outcome` write. The Guard checks that the deployment exists in the
    lookback window, so the write records correlation, not proven causation.
    """
    from app.deployment_risk.repository import DeploymentRepository

    for claim in result.claims:
        if claim.claim_type.value == "recent_deployment" and claim.deployment_id:
            DeploymentRepository(db).link_incident_to_outcome(
                service_id=incident.service_id,
                detected_at=incident.detected_at,
                incident_id=incident.id,
                outcome="incident",
                deployment_id=claim.deployment_id,
            )
            logger.info(
                "healing.deployment_linked",
                incident_id=str(incident.id),
                deployment_id=claim.deployment_id,
            )
            return
    logger.info(
        "healing.deployment_not_linked",
        incident_id=str(incident.id),
        reason="no supported recent_deployment claim",
    )


def _analyse(db: Session, incident_id: str, incident: Any) -> dict[str, Any]:
    """Runs the graph for one incident and persists its diagnosis."""
    repository = IncidentRepository(db)
    incident_uuid = UUID(incident_id)
    repository.update_analysis(incident_uuid, status=IncidentStatus.ANALYZING.value)

    service = ServiceRepository(db).get_by_id(
        incident.service_id  # type: ignore[arg-type]
    )
    fingerprint: dict[str, Any] = incident.fingerprint or {}
    anomaly_type: Any = (
        fingerprint.get("anomaly_type") or incident.anomaly_type
    )
    bundle = build_evidence(
        db,
        service_id=incident.service_id,  # type: ignore[arg-type]
        service_name=(
            str(service.name)
            if service is not None
            else str(incident.service_id)
        ),
        detected_at=incident.detected_at,  # type: ignore[arg-type]
        incident_id=incident_uuid,
        anomaly_type=anomaly_type,
    )
    deps = GraphDeps(
        llm=LlmClient(db),
        deadline=time.monotonic() + settings.INCIDENT_ANALYSIS_TIMEOUT_SECONDS,
        repository=repository,
    )
    started = time.monotonic()
    result, timed_out = run_incident_graph(deps, bundle=bundle, incident_id=incident_id)
    elapsed_ms = int((time.monotonic() - started) * 1000)

    repository.update_analysis(
        incident_uuid,
        status=IncidentStatus.DIAGNOSED.value,
        anomaly_type=result.anomaly_type.value,
        severity=result.severity.value,
        root_cause=result.root_cause,
        confidence_score=result.confidence,
        remediation_action=result.recommended_action.value,
        supported_claims=[c.as_dict() for c in result.claims],
        rejected_claims=result.rejected_dicts(),
    )
    logger.info(
        "incident_analysis.completed",
        incident_id=incident_id,
        status=IncidentStatus.DIAGNOSED.value,
        source=result.source.value,
        confidence=result.confidence,
        supported_claims=len(result.claims),
        rejected_claims=len(result.rejected_claims),
        timed_out=timed_out,
        elapsed_ms=elapsed_ms,
    )
    _publish_terminal_stage(
        incident_id,
        AnalysisStage.COMPLETE,
        f"diagnosed via {result.source.value} in {elapsed_ms}ms",
    )
    publish_event(
        INCIDENT_DIAGNOSED,
        {
            "incident_id": incident_id,
            "root_cause": result.root_cause,
            "confidence": result.confidence,
            "recommended_action": result.recommended_action.value,
            "rejected_claims": result.rejected_dicts(),
        },
    )

    # --- Phase 8: evaluate gates, execute, publish ---
    # P8-4: the diagnosis is committed BEFORE healing runs, and healing gets
    # its own transaction. A healing failure rolls back only its own work; it
    # can no longer discard a diagnosis that was already stored.
    db.commit()
    try:
        service_name = str(service.name) if service is not None else None
        _link_deployment_outcome(db, incident, result)
        row = app.healing.service.evaluate_and_execute(
            db, incident=incident, service_name=service_name
        )
        db.commit()
        # Log the outcome regardless; a broken healing check must not
        # mark the analysis failed, per Rule R-77.
        if row is not None:
            logger.info(
                "healing.gate_eval",
                incident_id=incident_id,
                action=row.action_type,
                exec=row.executed,
                success=row.success if row.success is not None else None,
            )
    except Exception as exc:  # noqa: BLE001 — healing never blocks analysis
        # Only the healing transaction is discarded; the diagnosis above is
        # already committed.
        db.rollback()
        logger.error(
            "healing.evaluation_failed",
            incident_id=incident_id,
            error=str(exc),
        )
    # ----------------------------

    return {
        "incident_id": incident_id,
        "status": "diagnosed",
        "source": result.source.value,
        "confidence": result.confidence,
        "timed_out": timed_out,
    }


@celery.task(
    bind=True,
    name="incident_analysis.run_incident_analysis",
    max_retries=settings.CELERY_MAX_RETRIES,
    default_retry_delay=settings.CELERY_RETRY_BASE_DELAY_SECONDS,
    acks_late=True,
)
def run_incident_analysis(self: Task, incident_id: str) -> dict:
    """Loads the incident, runs the 3-node graph, stores the diagnosis."""
    db: Session = SessionLocal()
    try:
        incident = IncidentRepository(db).get_by_id(UUID(incident_id))
        if incident is None:
            # Not retryable: the row is gone. Log and stop (R-41).
            logger.warn("incident_analysis.incident_not_found", incident_id=incident_id)
            return {"incident_id": incident_id, "status": "not_found"}
        if incident.status == IncidentStatus.RESOLVED.value:
            logger.info("incident_analysis.skipped_resolved", incident_id=incident_id)
            return {"incident_id": incident_id, "status": "already_resolved"}
        return _analyse(db, incident_id, incident)
    except Exception as exc:  # noqa: BLE001 — any DB/LLM/transport failure retries
        db.rollback()
        # retry_or_fail re-raises (via task.retry) while retries remain, so
        # the lines below only run once retries are exhausted.
        outcome = retry_or_fail(
            self,
            exc,
            "incident_analysis.failed_permanently",
            incident_id=incident_id,
        )
        _mark_failed(db, incident_id, exc)
        return outcome
    finally:
        db.close()


def _mark_failed(db: Session, incident_id: str, exc: Exception) -> None:
    """Leaves the incident in a truthful terminal state after retries.

    Without this the row would stay `analyzing` forever, and the dedupe rule
    would then block every future incident for that service — a real
    availability bug, not a cosmetic one.
    """
    try:
        IncidentRepository(db).update_analysis(
            UUID(incident_id), status=IncidentStatus.FAILED.value
        )
        _publish_terminal_stage(
            incident_id, AnalysisStage.FAILED, f"analysis failed: {exc}"
        )
    except Exception as inner:  # noqa: BLE001 — already on the failure path
        logger.error(
            "incident_analysis.failed_to_mark_failed",
            incident_id=incident_id,
            error=str(inner),
        )
