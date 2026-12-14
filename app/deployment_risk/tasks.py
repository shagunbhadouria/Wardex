"""Celery tasks for the deployment_risk feature (Blueprint v2 Phase 6).

Mirrors app.ingestion.tasks' Phase 5 pattern exactly: async dispatch
off the request path, retry with exponential backoff, acks_late so a
worker crash requeues rather than silently drops a deployment's
scoring pass. See that module's docstring for the full reasoning —
not repeated here since it's the same reasoning, not different
reasoning that happens to look similar.

TECH DEBT: OBS-002 (same marker as ingestion/tasks.py — one shared
concern, not two separate debts) — no dead-letter table yet. Deferred
for the same reason: real scope, not speculative.
"""

from uuid import UUID

from celery import Task
from sqlalchemy.orm import Session

# Same reasoning as app.ingestion.tasks' identical import: the Celery
# worker process only imports what app.celery_app's `include=[...]`
# lists, so Deployment's FK to services.id needs services registered
# on Base.metadata in THIS process too, independently of whichever
# other task module happened to import it first (Python's module cache
# means it's only loaded once either way, but every task module that
# needs it should say so explicitly rather than relying on import
# order between unrelated modules).
import app.services.models  # noqa: F401,E402
from app.celery_app import celery
from app.config import settings
from app.database import SessionLocal
from app.deployment_risk.model import get_scorer
from app.deployment_risk.models import Deployment
from app.deployment_risk.repository import DeploymentRepository
from app.services.repository import ServiceRepository
from app.shared.celery_retry import retry_or_fail
from app.shared.events import DEPLOYMENT_SCORED, publish_event
from app.shared.logging import logger


def _feature_row(deployment: Deployment) -> list[float]:
    """The 6 XGBoost features in FEATURE_NAMES order (Blueprint 2.3)."""
    return [
        float(deployment.lines_changed or 0),
        float(deployment.files_changed or 0),
        float(deployment.pr_review_count or 0),
        float(deployment.deploy_hour or 0),
        float(deployment.day_of_week or 0),
        float(deployment.author_incident_rate or 0.0),
    ]


def _publish_scored(
    db: Session,
    deployment: Deployment,
    risk_score: float,
    explanation: dict,
) -> None:
    """Emits `deployment_scored` (Blueprint 2.4), closing tech debt OBS-003.

    Until Phase 7 the webhook returned `risk_score: null` and there was no
    way to retrieve the async result at all. Publishing here (and the
    dashboard socket forwarding it) is that retrieval path. Failure is
    non-fatal: the score is persisted and readable through
    GET /deployments regardless.
    """
    service = ServiceRepository(db).get_by_id(
        deployment.service_id  # type: ignore[arg-type]
    )
    publish_event(
        DEPLOYMENT_SCORED,
        {
            "deployment_id": str(deployment.id),
            "service_name": service.name if service is not None else None,
            "risk_score": risk_score,
            "top_features": explanation.get("top_features", []),
        },
    )


@celery.task(
    bind=True,
    name="deployment_risk.score_deployment",
    max_retries=settings.CELERY_MAX_RETRIES,
    default_retry_delay=settings.CELERY_RETRY_BASE_DELAY_SECONDS,
    acks_late=True,
)
def score_deployment(self: Task, deployment_id: str) -> dict:
    """Scores a deployment for risk and persists the result.

    deployment_id is a str because Celery messages are JSON and UUID
    isn't directly serializable; converted back here.
    """
    db: Session = SessionLocal()
    try:
        repo = DeploymentRepository(db)
        deployment = repo.get_by_id(UUID(deployment_id))
        if deployment is None:
            logger.warn(
                "deployment_risk.deployment_not_found", deployment_id=deployment_id
            )
            return {"deployment_id": deployment_id, "status": "not_found"}

        scorer = get_scorer()
        if scorer is None:
            logger.warn("deployment_risk.no_model_loaded")
            return {"deployment_id": deployment_id, "status": "no_model_loaded"}

        feature_row = _feature_row(deployment)
        risk_score, risk_explanation = scorer.score(feature_row)
        repo.update_risk_result(
            deployment.id,  # type: ignore[arg-type]  # TYPE-002
            risk_score=risk_score,
            risk_explanation=risk_explanation,
        )

        # TECH DEBT: ML-003 — resolved in Phase 8: write outcome after
        # three-gate healing evaluation. outcome is success/incident/rollback.
        # For now we set outcome = success when risk_score < 30,
        # incident when 30 <= risk_score < 70, rollback when risk_score >= 70.
        # The real Three-Gate system (Phase 8) will override this with
        # the gate-pass evaluation from the remediation repository.
        from app.config import settings as conf
        if risk_score < 30:
            deployment.outcome = "success"  # type: ignore[assignment]  # TYPE-002
        elif risk_score < 70:
            deployment.outcome = "incident"  # type: ignore[assignment]  # TYPE-002
        else:
            deployment.outcome = "rollback"  # type: ignore[assignment]  # TYPE-002

        logger.info(
            "deployment_risk.scored",
            deployment_id=deployment_id,
            service_id=str(deployment.service_id),
            risk_score=risk_score,
        )
        _publish_scored(db, deployment, risk_score, risk_explanation)
        return {
            "deployment_id": deployment_id,
            "status": "scored",
            "risk_score": risk_score,
        }
    except Exception as exc:  # noqa: BLE001 — any DB/connection failure retries
        db.rollback()
        return retry_or_fail(
            self,
            exc,
            "deployment_risk.failed_permanently",
            deployment_id=deployment_id,
        )
    finally:
        db.close()