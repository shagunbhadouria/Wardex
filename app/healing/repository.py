"""Read-write repository for the `remediations` table (Blueprint v2 2.3).

Phase 7 needs exactly one thing from this table: the list of remediation
attempts attached to an incident, because GET /incidents/:id returns
`{incident, remediations, llm_calls, similar_past[]}` in the locked
contract (Section 2.4). Nothing here writes, and nothing gates anything —
writing rows and the three-gate evaluation are Phase 8 scope (R-69), so
this file contains read methods for Phase 7 and write methods for Phase 8.

Keeping the query in a repository (not inline in the incident service)
preserves R-48's layering: healing owns its own table, so healing's
repository is where a query against it belongs, even when the caller is
another feature's service.
"""

from typing import Optional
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

    def get_by_id(self, remediation_id: UUID) -> Optional[Remediation]:
        """One attempt by id; None when the row is gone."""
        return (
            self.db.query(Remediation)
            .filter(Remediation.id == remediation_id)
            .one_or_none()
        )

    def record_outcome(
        self,
        row: Remediation,
        *,
        success: bool,
        recovery_time_seconds: int,
    ) -> Remediation:
        """Writes the verified recovery verdict (P8-1)."""
        row.success = success  # type: ignore[assignment]
        row.recovery_time_seconds = recovery_time_seconds  # type: ignore
        self.db.flush()
        return row

    def create(
        self,
        incident_id: UUID,
        action_type: str,
        gate1_passed: bool,
        gate2_passed: bool,
        gate3_passed: bool,
    ) -> Remediation:
        """Write a new remediation attempt row (Phase 8 scope)."""
        row = Remediation(
            incident_id=incident_id,
            action_type=action_type,
            gate1_passed=gate1_passed,
            gate2_passed=gate2_passed,
            gate3_passed=gate3_passed,
            executed=False,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def update_gates(
        self,
        row: Remediation,
        *,
        gate1_passed: bool | None = None,
        gate2_passed: bool | None = None,
        gate3_passed: bool | None = None,
        success: bool | None = None,
    ) -> Remediation:
        """Update gate pass/fail status and success flag (Phase 8 three-gate)."""
        if gate1_passed is not None:
            row.gate1_passed = gate1_passed  # type: ignore[assignment]
        if gate2_passed is not None:
            row.gate2_passed = gate2_passed  # type: ignore[assignment]
        if gate3_passed is not None:
            row.gate3_passed = gate3_passed  # type: ignore[assignment]
        if success is not None:
            row.success = success  # type: ignore[assignment]
        self.db.flush()
        return row
