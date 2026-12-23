"""Repository for the `incidents` table (Blueprint v2 3.2).

Write methods (create/update_analysis/resolve) landed in Phase 7 together
with the code that first calls them — same "one unit of work" reasoning
as Phase 5/6's repositories. Before that this file was deliberately
read-only: a create() with no caller would have been speculative code
(R-07).

Every query here is plain SQLAlchemy; no raw SQL, no service-layer logic
(R-48: route -> service -> repository -> database).
"""

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.incident_analysis.enums import IncidentStatus
from app.incident_analysis.models import Incident

#: Statuses that mean "this service already has an in-flight incident".
#: Phase 7's confirmation rule (5.2) dedupes against these: a second
#: confirmed spike while one is open/analyzing must not open a second row.
ACTIVE_STATUSES: tuple[str, ...] = (
    IncidentStatus.OPEN.value,
    IncidentStatus.ANALYZING.value,
)


class IncidentRepository:
    """Repository for Incident — list/detail/create/analyze/resolve."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_all(
        self,
        status: Optional[str] = None,
        severity: Optional[str] = None,
        limit: int = 100,
    ) -> list[Incident]:
        query = self._filtered(status, severity)
        return (  # type: ignore[no-any-return]
            query.order_by(Incident.detected_at.desc()).limit(limit).all()
        )

    def count_all(
        self, status: Optional[str] = None, severity: Optional[str] = None
    ) -> int:
        """Total matching rows, independent of the page `limit`.

        GET /incidents returns `{incidents[], total}` (Blueprint 2.4).
        Reporting the length of a limited page as `total` would silently
        lie as soon as there are more rows than the limit, so the count is
        a separate query rather than `len()`.
        """
        count = (
            self._filtered(status, severity)
            .with_entities(func.count(Incident.id))
            .scalar()
        )
        return int(count or 0)

    def _filtered(self, status: Optional[str], severity: Optional[str]) -> Any:
        query = self.db.query(Incident)
        if status is not None:
            query = query.filter(Incident.status == status)
        if severity is not None:
            query = query.filter(Incident.severity == severity)
        return query

    def get_by_id(self, incident_id: UUID) -> Optional[Incident]:
        return self.db.query(Incident).filter(Incident.id == incident_id).first()

    def get_active_for_service(self, service_id: UUID) -> Optional[Incident]:
        """The service's open/analyzing incident, if one exists (dedupe)."""
        return (
            self.db.query(Incident)
            .filter(
                Incident.service_id == service_id,
                Incident.status.in_(ACTIVE_STATUSES),
            )
            .order_by(Incident.detected_at.desc())
            .first()
        )

    def create(
        self,
        *,
        service_id: UUID,
        severity: str,
        anomaly_type: str,
        fingerprint: dict[str, Any],
        detected_at: datetime,
        status: str = IncidentStatus.OPEN.value,
    ) -> Incident:
        incident = Incident(
            service_id=service_id,
            status=status,
            severity=severity,
            anomaly_type=anomaly_type,
            fingerprint=fingerprint,
            detected_at=detected_at,
        )
        self.db.add(incident)
        self.db.commit()
        self.db.refresh(incident)
        return incident

    def update_analysis(
        self,
        incident_id: UUID,
        *,
        status: str,
        anomaly_type: Optional[str] = None,
        severity: Optional[str] = None,
        root_cause: Optional[str] = None,
        confidence_score: Optional[float] = None,
        remediation_action: Optional[str] = None,
        supported_claims: Optional[list[dict[str, Any]]] = None,
        rejected_claims: Optional[list[dict[str, Any]]] = None,
    ) -> Optional[Incident]:
        """Persists a pipeline result. None (no-op) if the row is gone.

        Nullable fields are only written when provided, so the task can
        persist the Coordinator's classification before the Analysis node
        has run without wiping an existing root_cause to NULL during a
        re-run (idempotency, 5.6).
        """
        incident = self.get_by_id(incident_id)
        if incident is None:
            return None
        incident.status = status  # type: ignore[assignment]  # TYPE-002
        if anomaly_type is not None:
            incident.anomaly_type = anomaly_type  # type: ignore  # TYPE-002
        if severity is not None:
            incident.severity = severity  # type: ignore[assignment]  # TYPE-002
        if root_cause is not None:
            incident.root_cause = root_cause  # type: ignore[assignment]  # TYPE-002
        if confidence_score is not None:
            incident.confidence_score = confidence_score  # type: ignore  # TYPE-002
        if remediation_action is not None:
            incident.remediation_action = remediation_action  # type: ignore  # TYPE-002
        if supported_claims is not None:
            incident.supported_claims = supported_claims  # type: ignore  # TYPE-002
        if rejected_claims is not None:
            incident.rejected_claims = rejected_claims  # type: ignore  # TYPE-002
        self.db.commit()
        self.db.refresh(incident)
        return incident

    def resolve(
        self,
        incident_id: UUID,
        *,
        postmortem: str,
        resolved_at: datetime,
    ) -> Optional[Incident]:
        incident = self.get_by_id(incident_id)
        if incident is None:
            return None
        incident.status = IncidentStatus.RESOLVED.value  # type: ignore  # TYPE-002
        incident.resolved_at = resolved_at  # type: ignore[assignment]  # TYPE-002
        incident.postmortem = postmortem  # type: ignore[assignment]  # TYPE-002
        self.db.commit()
        self.db.refresh(incident)
        return incident

    def list_similar_past(
        self,
        *,
        service_id: UUID,
        anomaly_type: Optional[str],
        time_bucket: Optional[str],
        exclude_id: UUID,
        limit: int = 5,
    ) -> list[Incident]:
        """Resolved incidents matching the fingerprint (5.3: plain SQL
        filter on service + anomaly_type + time_bucket, NO embeddings).

        Blueprint v2 1.2 cut pgvector ANN retrieval for exactly this
        reason: a demo corpus is dozens of rows, so a filtered query is
        the honest tool. JSONB accessors are used because the fingerprint
        (Blueprint 2.2: "JSON support for fingerprints") is the stored
        representation of those three components.

        A missing anomaly_type/time_bucket narrows nothing, which is
        deliberate — an early incident whose fingerprint is incomplete
        should still find past incidents on the same service rather than
        silently returning none.
        """
        query = self.db.query(Incident).filter(
            Incident.service_id == service_id,
            Incident.status == IncidentStatus.RESOLVED.value,
            Incident.id != exclude_id,
        )
        if anomaly_type:
            query = query.filter(
                Incident.fingerprint["anomaly_type"].astext == anomaly_type
            )
        if time_bucket:
            query = query.filter(
                Incident.fingerprint["time_bucket"].astext == time_bucket
            )
        return (  # type: ignore[no-any-return]
            query.order_by(Incident.detected_at.desc()).limit(limit).all()
        )
