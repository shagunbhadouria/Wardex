"""Service layer for the deployment_risk feature (Blueprint v2 3.2:
routes validate and call a service; business logic lives here)."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.deployment_risk.models import Deployment
from app.deployment_risk.payload_parser import compute_time_features, parse_push_payload
from app.deployment_risk.repository import DeploymentRepository
from app.deployment_risk.tasks import score_deployment
from app.services.service import ServiceService
from app.shared.celery_retry import dispatch_task
from app.shared.logging import logger


class DeploymentService:
    """Business logic for recording and listing deployments."""

    def __init__(self, db: Session) -> None:
        self.repo = DeploymentRepository(db)
        self.service_service = ServiceService(db)

    def list_deployments(self, service_id: UUID | None, limit: int) -> list[Deployment]:
        return self.repo.list_all(service_id=service_id, limit=limit)

    def record_push(self, service_id: UUID, payload: dict[str, Any]) -> Deployment:
        """Parses a verified GitHub push payload, persists a Deployment
        and dispatches async XGBoost scoring (Blueprint 2.1 flow).

        TECH DEBT: IDEM-001 — no idempotency: a redelivered webhook (GitHub
        retries on timeout) creates a second row for the same commit_sha,
        which also double-counts toward author_incident_rate. Add a unique
        (service_id, commit_sha) constraint + upsert when this is observed.

        TECH DEBT: ML-002 — pr_review_count is stored as 0 because a push
        event carries no review data, and author_incident_rate is 0.0 for
        an author with no history. Both are real model inputs, so scores
        for new authors and unreviewed pushes are approximate until PR
        review events are ingested.
        """
        parsed = parse_push_payload(payload)
        self.service_service.get_service_or_404(service_id)

        deploy_hour, day_of_week = compute_time_features()
        deployment_id = uuid4()
        rate = self.repo.author_incident_rate(
            parsed.author_github, exclude_deployment_id=deployment_id
        )
        deployment = self.repo.create(
            deployment_id=deployment_id,
            service_id=service_id,
            commit_sha=parsed.commit_sha,
            author_github=parsed.author_github,
            deployed_at=datetime.now(timezone.utc),
            lines_changed=parsed.lines_changed,
            files_changed=parsed.files_changed,
            pr_review_count=0,
            deploy_hour=deploy_hour,
            day_of_week=day_of_week,
            author_incident_rate=rate,
        )
        logger.info(
            "deployment.recorded",
            deployment_id=str(deployment.id),
            service_id=str(service_id),
        )
        dispatch_task(
            score_deployment,
            str(deployment.id),
            event="deployment_risk.dispatch_failed",
            deployment_id=str(deployment.id),
        )
        return deployment
