"""Read-only repository for the `remediations` table (Blueprint v2 2.3).

Phase 7 needs exactly one thing from this table: the list of remediation
attempts attached to an incident, because GET /incidents/:id returns
`{incident, remediations, llm_calls, similar_past[]}` in the locked
contract (Section 2.4). Nothing here writes, and nothing gates anything —
writing rows and the three-gate evaluation are Phase 8 scope (R-69), so
this file deliberately contains only the read the contract requires.

Keeping the query in a repository (not inline in the incident service)
preserves R-48's layering: healing owns its own table, so healing's
repository is where a query against it belongs, even when the caller is
another feature's service.
"""

from uuid import UUID

from sqlalchemy.orm import Session

from app.healing.models import Remediation


class RemediationRepository:
    """Repository for Remediation."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_incident(self, incident_id: UUID) -> list[Remediation]:
        """Remediation attempts for one incident, oldest first."""
        return (
            self.db.query(Remediation)
            .filter(Remediation.incident_id == incident_id)
            .order_by(Remediation.executed_at.asc())
            .all()
        )
