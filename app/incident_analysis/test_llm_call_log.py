"""Tests for the LlmCallLog model (Rule R-44, R-17, R-45)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.incident_analysis.models import Incident, LlmCallLog
from app.services.models import Service


def _make_incident(db_session: Session, name: str = "llm-log-test-service") -> Incident:
    svc = Service(name=name)
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)

    incident = Incident(service_id=svc.id, severity="high")
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)
    return incident


def test_llm_call_log_incident_id_is_genuinely_optional(db_session: Session) -> None:
    """Unlike remediations.incident_id (NOT NULL), this FK is nullable
    per the blueprint's own spec — a call can be logged with no
    incident_id at all, and this must succeed, not just be tolerated."""
    log_entry = LlmCallLog(
        model="llama-3.1-70b-versatile",
        prompt_tokens=100,
        completion_tokens=50,
        latency_ms=800,
        success=True,
    )
    db_session.add(log_entry)
    db_session.commit()
    db_session.refresh(log_entry)

    assert log_entry.id is not None
    assert log_entry.incident_id is None
    assert log_entry.stage is None


def test_llm_call_log_rejects_invalid_incident_id_when_given(
    db_session: Session,
) -> None:
    """Nullable does not mean unenforced — a supplied incident_id must
    still reference a real row."""
    log_entry = LlmCallLog(
        incident_id=uuid.uuid4(),  # doesn't exist
        model="llama-3.1-70b-versatile",
        prompt_tokens=100,
        completion_tokens=50,
        latency_ms=800,
        success=True,
    )
    db_session.add(log_entry)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_llm_call_log_with_real_incident_and_stage(db_session: Session) -> None:
    incident = _make_incident(db_session)

    log_entry = LlmCallLog(
        stage="coordinator",
        incident_id=incident.id,
        model="llama-3.1-70b-versatile",
        prompt_tokens=200,
        completion_tokens=80,
        latency_ms=1200,
        success=True,
    )
    db_session.add(log_entry)
    db_session.commit()
    db_session.refresh(log_entry)

    assert log_entry.incident_id == incident.id
    assert log_entry.stage == "coordinator"


def test_llm_call_log_records_failure_with_error_message(db_session: Session) -> None:
    log_entry = LlmCallLog(
        stage="analysis",
        model="llama-3.1-70b-versatile",
        prompt_tokens=150,
        completion_tokens=0,
        latency_ms=5000,
        success=False,
        error_message="Groq API rate limit exceeded",
    )
    db_session.add(log_entry)
    db_session.commit()
    db_session.refresh(log_entry)

    assert log_entry.success is False
    assert log_entry.error_message == "Groq API rate limit exceeded"


def test_llm_call_log_per_stage_ordering() -> None:
    """Exercises ix_llm_call_log_stage_called_at — same transaction-
    scoped NOW() issue as metric_snapshots' ordering test, so explicit
    distinct timestamps are used rather than relying on server_default.
    """
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        base_time = datetime.now(timezone.utc)
        for i, latency in enumerate((100, 200, 300)):
            db.add(
                LlmCallLog(
                    stage="coordinator",
                    model="llama-3.1-70b-versatile",
                    prompt_tokens=10,
                    completion_tokens=10,
                    latency_ms=latency,
                    success=True,
                    called_at=base_time + timedelta(seconds=i),
                )
            )
        db.commit()

        rows = (
            db.query(LlmCallLog)
            .filter(LlmCallLog.stage == "coordinator")
            .order_by(LlmCallLog.called_at.desc())
            .all()
        )
        latencies = [
            row.latency_ms for row in rows if row.latency_ms in (100, 200, 300)
        ]
        assert latencies == [300, 200, 100]
    finally:
        db.query(LlmCallLog).filter(LlmCallLog.stage == "coordinator").delete()
        db.commit()
        db.close()
