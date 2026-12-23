"""Pydantic schemas for deployment routes (Blueprint v2 Section 2.4)."""

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel


class DeploymentWebhookResponse(BaseModel):
    """Response payload for POST /deployments/webhook."""

    deployment_id: UUID
    risk_score: Optional[float] = None  # None: scoring is async (OBS-003)
    risk_explanation: Optional[dict[str, Any]] = None


class DeploymentResponse(BaseModel):
    """A single deployment record.

    Phase 12 QA fix (BUG-016): the six XGBoost input features and
    risk_explanation were stored correctly in the DB but missing from this
    schema, so GET /deployments silently dropped them. Blueprint 2.3
    requires every scored deployment to expose its top contributing
    features. All new fields are Optional so unscored or older rows still
    serialize.
    """

    model_config = {"from_attributes": True}

    id: UUID
    service_id: UUID
    commit_sha: str
    author_github: str
    lines_changed: Optional[int] = None
    files_changed: Optional[int] = None
    pr_review_count: Optional[int] = None
    deploy_hour: Optional[int] = None
    day_of_week: Optional[int] = None
    author_incident_rate: Optional[float] = None
    risk_score: Optional[float] = None
    risk_explanation: Optional[dict[str, Any]] = None
    outcome: Optional[str] = None
    deployed_at: datetime


class DeploymentListResponse(BaseModel):
    """Response payload for GET /deployments."""

    deployments: list[DeploymentResponse]
