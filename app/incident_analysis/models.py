"""SQLAlchemy model for the `incidents` table (Blueprint v2 2.3).

TECH DEBT: DB-004 — this is the only table in the blueprint with NO
column type/constraint table at all (2.3 only lists it as prose: "Kept:
id, service_id, status, severity, anomaly_type, fingerprint (JSONB),
root_cause, confidence_score, remediation_action, remediation_success,
postmortem, detected_at, resolved_at"). Every type decision below is
reconstructed from cross-referencing three other sections, not the
table's own spec — flagged here rather than silently invented, per
R-08/CR-03. Sources used:
  - id, service_id, status, severity, detected_at, resolved_at: matched
    against Phase 2's existing IncidentSummary schema
    (app/incident_analysis/schemas.py), which already committed to
    UUID/UUID/str/str/datetime/Optional[datetime].
  - fingerprint: Section 2.2 explicitly says "JSON support for
    fingerprints" and 1.2/6.3 describe it as filtered on "service,
    error type, time bucket" — JSONB.
  - root_cause, confidence_score: match the incident_diagnosed
    WebSocket event (2.4): "{ incident_id, root_cause, confidence,
    recommended_action, rejected_claims }" — root_cause is free text,
    confidence is numeric (assumed FLOAT 0-1, consistent with
    CONFIDENCE_GATE_THRESHOLD=0.82 already in .env.example).
  - anomaly_type, remediation_action: no direct spec anywhere: assumed
    VARCHAR, short categorical strings, consistent with `status` and
    `severity`'s treatment.
  - remediation_success: BOOLEAN, nullable (unknown until a remediation
    is actually attempted).
  - postmortem: Section 1.2/4.5 call it "plain-text" explicitly — TEXT.
This reasoning should be logged in the Decision Register per R-08/CR-03,
same as every other cross-cutting decision this session.
"""

import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.sql import func

from app.database import Base


class Incident(Base):
    """A detected incident, analyzed by the LangGraph pipeline (Phase 7)."""

    __tablename__ = "incidents"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    service_id = Column(UUID(as_uuid=True), ForeignKey("services.id"), nullable=False)
    status = Column(String(20), nullable=False, server_default="open")
    severity = Column(String(20), nullable=False)
    anomaly_type = Column(String(50), nullable=True)
    fingerprint = Column(JSONB, nullable=True)
    root_cause = Column(Text, nullable=True)
    confidence_score = Column(Float, nullable=True)
    remediation_action = Column(String(50), nullable=True)
    remediation_success = Column(Boolean, nullable=True)
    postmortem = Column(Text, nullable=True)
    supported_claims = Column(JSONB, nullable=True)
    rejected_claims = Column(JSONB, nullable=True)
    detected_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class LlmCallLog(Base):
    """A single logged call to the LLM API, per R-96.

    Implements Rule R-96 directly (log inputs, outputs, latency; cost is
    derivable from model + token counts, not stored redundantly as its
    own column). FKs into incidents, but nullably — unlike
    remediations.incident_id (NOT NULL), the blueprint's own spec for
    this column has no NOT NULL constraint, matched here deliberately,
    not an oversight.
    """

    __tablename__ = "llm_call_log"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    stage = Column(String(50), nullable=True, default=None)
    incident_id = Column(UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=True)
    model = Column(String(50), nullable=False)
    prompt_tokens = Column(Integer, nullable=False)
    completion_tokens = Column(Integer, nullable=False)
    latency_ms = Column(Integer, nullable=False)
    success = Column(Boolean, nullable=False)
    error_message = Column(Text, nullable=True, default=None)
    called_at = Column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_llm_call_log_incident_id", "incident_id"),
        # Blueprint 2.3: "per-stage latency in the dashboard." Verified
        # working pattern (same as metric_snapshots' composite DESC
        # index) — class-body column reference, .desc() call, confirmed
        # via a standalone compile check before it was first used.
        Index("ix_llm_call_log_stage_called_at", stage, called_at.desc()),
    )
