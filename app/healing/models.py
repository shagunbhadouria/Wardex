"""SQLAlchemy model for the `remediations` table (Blueprint v2 2.3).

Every automated remediation action, successful or not. Gate 3 (R-100,
three-gate self-healing) reads this table directly via COUNT — Phase 8.
FKs into incidents (must exist first, R-70).
"""

import uuid

from sqlalchemy import Boolean, Column, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID
from sqlalchemy.sql import func

from app.database import Base


class Remediation(Base):
    """A single self-healing action attempt, gated by the three-gate system."""

    __tablename__ = "remediations"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    incident_id = Column(
        UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False
    )
    action_type = Column(String(50), nullable=False)
    gate1_passed = Column(Boolean, nullable=False)
    gate2_passed = Column(Boolean, nullable=False)
    gate3_passed = Column(Boolean, nullable=False)
    executed = Column(Boolean, nullable=False, server_default="false")
    success = Column(Boolean, nullable=True, default=None)
    recovery_time_seconds = Column(Integer, nullable=True, default=None)
    executed_at = Column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_remediations_incident_id", "incident_id"),
        # Blueprint 2.3: this is what Gate 3 queries directly —
        # SELECT COUNT(*) FROM remediations WHERE action_type = ? AND
        # success = true.
        Index("ix_remediations_action_type_success", "action_type", "success"),
    )
