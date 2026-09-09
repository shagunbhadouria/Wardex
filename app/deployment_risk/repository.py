"""Repository for the `deployments` table (Blueprint v2 3.2).

Read-only for now — deliberately no create()/score() methods. Those
belong to Phase 6 (XGBoost risk scoring, which POST /deployments/webhook
will call once it exists) — adding them here now would be unbacked
speculative code, not real Phase 3 scope.
"""

from typing import Optional
from uuid import UUID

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
