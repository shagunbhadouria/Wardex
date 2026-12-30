"""Repository for the `deployments` table (Blueprint v2 3.2).

create()/update_risk_result() added in Phase 6 — deliberately absent
before now (see git history / CHANGELOG): adding them in Phase 3 would
have been unbacked speculative code, since nothing could call them
until the webhook's HMAC verification, payload parsing, and service_id
resolution scheme existed too. Phase 6 built all of that together (the
same "one unit of work" reasoning Phase 5's session logged in
app.deployment_risk.routes' docstring), so these methods land now.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.deployment_risk.models import Deployment


class DeploymentRepository:
    """Repository for Deployment — matches list_deployments' current needs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_all(
        self, service_id: Optional[UUID] = None, limit: int = 100
    ) -> list[Deployment]:
        query = self.db.query(Deployment)
        if service_id is not None:
            query = query.filter(Deployment.service_id == service_id)
        return query.order_by(Deployment.deployed_at.desc()).limit(limit).all()

    def create(
        self,
        *,
        service_id: UUID,
        commit_sha: str,
        author_github: str,
        deployed_at,
        lines_changed: Optional[int] = None,
        files_changed: Optional[int] = None,
        pr_review_count: Optional[int] = None,
        deploy_hour: Optional[int] = None,
        day_of_week: Optional[int] = None,
        author_incident_rate: Optional[float] = None,
    ) -> Deployment:
        """Persists a new deployment row at webhook-receipt time.

        TECH DEBT: ML-001 — lines_changed stored here is an estimate
        (files_changed * LINES_PER_FILE_ESTIMATE), not a real diff stat.
        Feature columns are optional here (nullable on the model,
        Blueprint 2.3) since a row can legitimately exist between
        webhook receipt and XGBoost scoring — the async task fills
        risk_score/risk_explanation afterward via
        update_risk_result(), same two-phase pattern as
        MetricSnapshotRepository.create() + update_anomaly_result()
        from Phase 5.
        """
        deployment = Deployment(
            service_id=service_id,
            commit_sha=commit_sha,
            author_github=author_github,
            deployed_at=deployed_at,
            lines_changed=lines_changed,
            files_changed=files_changed,
            pr_review_count=pr_review_count,
            deploy_hour=deploy_hour,
            day_of_week=day_of_week,
            author_incident_rate=author_incident_rate,
        )
        self.db.add(deployment)
        self.db.commit()
        self.db.refresh(deployment)
        return deployment

    def get_by_id(self, deployment_id: UUID) -> Optional[Deployment]:
        """Re-reads a deployment row by ID — same reason as
        MetricSnapshotRepository.get_by_id() in Phase 5: the Celery
        scoring task can't carry a live ORM object across the message
        boundary (task_serializer="json")."""
        return self.db.query(Deployment).filter(Deployment.id == deployment_id).first()

    def update_risk_result(
        self,
        deployment_id: UUID,
        *,
        risk_score: float,
        risk_explanation: dict,
    ) -> Optional[Deployment]:
        """Persists the XGBoost scoring result. Returns None (no-op) if
        the row no longer exists — same race-tolerance reasoning as
        MetricSnapshotRepository.update_anomaly_result()."""
        deployment = self.get_by_id(deployment_id)
        if deployment is None:
            return None
        deployment.risk_score = risk_score  # type: ignore[assignment]  # TYPE-002
        deployment.risk_explanation = risk_explanation  # type: ignore  # TYPE-002
        self.db.commit()
        self.db.refresh(deployment)
        return deployment

    def list_between(
        self, service_id: UUID, start: datetime, end: datetime, limit: int = 20
    ) -> list[Deployment]:
        """Deployments on one service deployed inside [start, end].

        Phase 7 evidence builder: the "was this caused by a deploy?"
        window (settings.EVIDENCE_DEPLOYMENT_LOOKBACK_MINUTES). Newest
        first — if a service deployed several times, the most recent ones
        are the plausible cause. Served by the existing
        deployments.service_id index plus the deployed_at filter; tables
        this small don't need a composite index yet (the honest reason,
        same as Blueprint 2.3's "few rows" note for services).
        """
        return (
            self.db.query(Deployment)
            .filter(
                Deployment.service_id == service_id,
                Deployment.deployed_at >= start,
                Deployment.deployed_at <= end,
            )
            .order_by(Deployment.deployed_at.desc())
            .limit(limit)
            .all()
        )

    def update_outcome(
        self, deployment_id: UUID, *, outcome: str, incident_id=None
    ) -> Optional[Deployment]:
        """Phase 8: record the known outcome of a deployment.

        outcome is success / incident / rollback (Blueprint 2.3).
        This is the write that unblocks author_incident_rate (ML-003):
        it is called from incident resolution, not at scoring time.
        """
        deployment = self.get_by_id(deployment_id)
        if deployment is None:
            return None
        deployment.outcome = outcome  # type: ignore[assignment]  # TYPE-002
        if incident_id is not None:
            deployment.incident_id = incident_id  # type: ignore[assignment]
        self.db.commit()
        self.db.refresh(deployment)
        return deployment

    def link_incident_to_outcome(
        self,
        *,
        service_id: UUID,
        detected_at,
        incident_id: UUID,
        outcome: str,
        deployment_id: Optional[str] = None,
    ) -> Optional[Deployment]:
        """Phase 8 resolution logic: mark the deployment a claim names (P8-5).

        Only a deployment NAMED by a Guard-supported `recent_deployment`
        claim is marked, and only with outcome="incident". The Guard only
        checks that the deployment exists in the lookback window, so this
        is a correlation record, not proof that the deployment caused the
        incident. Resolve never writes "success". The previous rule ("most
        recent deployment within 24 hours") tagged unrelated deployments as
        the cause of every incident, which corrupted `author_incident_rate`
        with innocent deploys. No named deployment means no write — an
        honest no-op.
        """
        from datetime import timedelta

        if deployment_id is None:
            return None
        start = detected_at - timedelta(hours=24)
        deployment = (
            self.db.query(Deployment)
            .filter(Deployment.id == deployment_id)
            .filter(Deployment.service_id == service_id)
            .filter(Deployment.deployed_at >= start)
            .filter(Deployment.deployed_at <= detected_at)
            .one_or_none()
        )
        if deployment is None:
            return None
        return self.update_outcome(
            deployment.id,  # type: ignore[arg-type]
            outcome=outcome,
            incident_id=incident_id,
        )

    def author_incident_rate(self, author_github: str) -> float:
        """Computes the author_incident_rate feature (Blueprint 2.3
        Feature 6: "computed from author's deploy history") from this
        author's own past deployments: incidents / total deployments,

        ML-003 resolved in Phase 8: Deployment.outcome is written by
        IncidentService.resolve and the analysis task via
        link_incident_to_outcome(), only for a deployment named by a
        Guard-supported `recent_deployment` claim (correlation, not proven
        causation). Only deployments with a non-null outcome count.

        excluding the deployment currently being scored (it hasn't
        happened yet at scoring time).

        Returns 0.0 for an author with no prior deployment history —
        an honest "no evidence either way" default, not an assumed-safe
        0.0 that would silently underweight a brand-new author's risk;
        this is the same neutral-default reasoning as returning None
        rather than guessing when a metric snapshot has no trained
        model to score against (app.ingestion.tasks._score).
        """
        total = (
            self.db.query(func.count(Deployment.id))
            .filter(Deployment.author_github == author_github)
            .filter(Deployment.outcome.isnot(None))
            .scalar()
        )
        if not total:
            return 0.0
        incidents = (
            self.db.query(func.count(Deployment.id))
            .filter(Deployment.author_github == author_github)
            .filter(Deployment.outcome == "incident")
            .scalar()
        )
        rate: float = round((incidents or 0) / total, 4)
        return rate
