"""SQLAlchemy model for the `deployments` table (Blueprint v2 2.3).

FKs into services (must exist first, R-70). Also FKs into incidents —
that constraint was deferred (TECH DEBT: DB-003, now RESOLVED by
migration 6ce7fb2f0e38) since incidents didn't exist yet when this
table was first created.

TECH DEBT: DB-005 — nullability for this table is NOT specified in the
blueprint's own column table (unlike services/metric_snapshots, which
have an explicit Constraint column; this one only has Type +
Description). Decided here rather than guessed silently:
  - service_id, commit_sha, author_github, deployed_at: NOT NULL — a
    deployment record without these means the webhook payload itself
    was malformed, not a legitimate partial state.
  - lines_changed..author_incident_rate (the 6 XGBoost features):
    nullable — Phase 6 (ML Models) computes these; a row can exist
    between webhook receipt and XGBoost scoring with these unset.
  - risk_score, risk_explanation, outcome, incident_id: nullable —
    filled in after scoring / after an incident occurs, if one does.
This reasoning should be logged in the Decision Register per R-08/CR-03.
"""

import uuid

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func

from app.database import Base


class Deployment(Base):
    """A tracked deployment event, scored for risk by XGBoost (Phase 6)."""

    __tablename__ = "deployments"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    service_id = Column(
        UUID(as_uuid=True), ForeignKey("services.id"), nullable=False
    )
    commit_sha = Column(String(40), nullable=False)
    author_github = Column(String(100), nullable=False)

    # 6 XGBoost features (Blueprint 2.3 "trimmed to 6 XGBoost features").
    # Nullable — computed by Phase 6, not at webhook-receipt time.
    lines_changed = Column(Integer, nullable=True)
    files_changed = Column(Integer, nullable=True)
    pr_review_count = Column(Integer, nullable=True)
    deploy_hour = Column(Integer, nullable=True)  # 0-23
    day_of_week = Column(Integer, nullable=True)  # 0=Monday
    author_incident_rate = Column(Float, nullable=True)

    # XGBoost output — nullable until scored.
    risk_score = Column(Float, nullable=True)
    risk_explanation = Column(JSONB, nullable=True)

    # Outcome tracking — nullable until known.
    outcome = Column(String(20), nullable=True)  # success, incident, rollback

    # TECH DEBT: DB-003 — RESOLVED. FK constraint is added at the DB
    # level by migration 6ce7fb2f0e38 (incidents didn't exist yet when
    # this table was first created — see that migration's docstring).
    incident_id = Column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=True
    )

    deployed_at = Column(DateTime(timezone=True), nullable=False)
