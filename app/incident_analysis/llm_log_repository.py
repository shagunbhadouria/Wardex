"""Repository for the `llm_call_log` table (R-96, Blueprint v2 2.3).

Two callers: app.incident_analysis.llm_client writes a row for every LLM
call (including failures), and GET /incidents/:id reads the rows back
for that incident. Column set is unchanged from Phase 3 — this phase only
started using it, exactly as the model's docstring said it would.
"""

from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.incident_analysis.models import LlmCallLog


class LlmCallLogRepository:
    """Repository for LlmCallLog."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self,
        *,
        stage: Optional[str],
        incident_id: Optional[UUID],
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        latency_ms: int,
        success: bool,
        error_message: Optional[str] = None,
    ) -> LlmCallLog:
        """Writes one log row.

        `stage` is nullable on the model and stays nullable here rather
        than being defaulted to a guessed value — a call that fails before
        a stage is known is logged with stage=None, which is truthful,
        instead of being mislabelled.
        """
        entry = LlmCallLog(
            stage=stage,
            incident_id=incident_id,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            success=success,
            error_message=error_message,
        )
        self.db.add(entry)
        self.db.commit()
        self.db.refresh(entry)
        return entry

    def list_for_incident(self, incident_id: UUID) -> list[LlmCallLog]:
        """Every call for one incident, oldest first (dashboard order)."""
        return (
            self.db.query(LlmCallLog)
            .filter(LlmCallLog.incident_id == incident_id)
            .order_by(LlmCallLog.called_at.asc())
            .all()
        )
