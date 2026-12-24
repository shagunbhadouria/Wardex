"""Pydantic schemas for incident routes (Blueprint v2 Section 2.4).

Phase 7 is additive here (R-14): `IncidentSummary` keeps its six original
fields and gains four OPTIONAL diagnosis fields, so any existing consumer of
the Phase 2 shape keeps working unchanged. No field was renamed or removed.
"""

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel


class IncidentSummary(BaseModel):
    """A single incident record in list views."""

    model_config = {"from_attributes": True}

    id: UUID
    service_id: UUID
    status: str
    severity: str
    detected_at: datetime
    resolved_at: Optional[datetime] = None
    # Phase 7 additions — populated once the analysis pipeline has run.
    root_cause: Optional[str] = None
    confidence_score: Optional[float] = None
    anomaly_type: Optional[str] = None
    remediation_action: Optional[str] = None
    supported_claims: Optional[list[dict[str, Any]]] = None
    rejected_claims: Optional[list[dict[str, Any]]] = None
    postmortem: Optional[str] = None


class IncidentListResponse(BaseModel):
    """Response payload for GET /incidents."""

    incidents: list[IncidentSummary]
    total: int


class IncidentDetail(BaseModel):
    """Full incident detail, matches GET /incidents/:id."""

    incident: Optional[IncidentSummary] = None
    remediations: list[dict[str, Any]] = []
    llm_calls: list[dict[str, Any]] = []
    similar_past: list[dict[str, Any]] = []


class IncidentResolveRequest(BaseModel):
    """Request body for POST /incidents/:id/resolve."""

    notes: Optional[str] = None


class IncidentResolveResponse(BaseModel):
    """Response payload for POST /incidents/:id/resolve."""

    incident: Optional[IncidentSummary] = None
    postmortem: Optional[str] = None
