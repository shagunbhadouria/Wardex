"""Repository for the `incidents` table (Blueprint v2 3.2).

Read-only for now — deliberately no resolve()/create() methods. Real
resolution logic (postmortem generation via LLM) is Phase 7 territory;
adding a stub method here now would be unbacked speculative code.
"""

from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.incident_analysis.models import Incident


class IncidentRepository:
    """Repository for Incident — matches list_incidents/get_incident's needs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_all(
        self,
        status: Optional[str] = None,
        severity: Optional[str] = None,
        limit: int = 100,
    ) -> list[Incident]:
        query = self.db.query(Incident)
        if status is not None:
            query = query.filter(Incident.status == status)
        if severity is not None:
            query = query.filter(Incident.severity == severity)
        return query.order_by(Incident.detected_at.desc()).limit(limit).all()

    def get_by_id(self, incident_id: UUID) -> Optional[Incident]:
        return self.db.query(Incident).filter(Incident.id == incident_id).first()
