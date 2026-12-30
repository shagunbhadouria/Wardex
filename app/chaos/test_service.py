"""Tests for chaos service logic (Rule R-44, Phase 11)."""

import time
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.chaos import service as chaos_service
from app.services.repository import ServiceRepository
from app.shared.errors import NotFoundError


@pytest.fixture(autouse=True)
def _clear_chaos():
    chaos_service.clear_all()
    yield
    chaos_service.clear_all()


def _service_id(db_session: Session) -> object:
    svc = ServiceRepository(db_session).create(
        name=f"chaos-service-{uuid4()}", environment="production"
    )
    return svc.id


def _skip_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chaos_service, "_drive_stream", lambda *a, **k: None)


def test_inject_high_error_rate_returns_scenario_id(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _skip_stream(monkeypatch)
    result = chaos_service.inject(
        scenario="high-error-rate",
        service_id=_service_id(db_session),  # type: ignore[arg-type]
        duration_seconds=60,
        db=db_session,
    )
    assert result["scenario_id"] == "high-error-rate"
    assert result["started_at"] > 0


def test_inject_memory_leak_returns_scenario_id(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _skip_stream(monkeypatch)
    result = chaos_service.inject(
        scenario="memory-leak",
        service_id=_service_id(db_session),  # type: ignore[arg-type]
        duration_seconds=60,
        db=db_session,
    )
    assert result["scenario_id"] == "memory-leak"


def test_inject_unknown_scenario_raises(db_session: Session) -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        chaos_service.inject(
            scenario="cpu-doom",
            service_id=uuid4(),
            duration_seconds=60,
            db=db_session,
        )


def test_inject_unknown_service_raises_not_found(db_session: Session) -> None:
    with pytest.raises(NotFoundError):
        chaos_service.inject(
            scenario="high-error-rate",
            service_id=uuid4(),
            duration_seconds=60,
            db=db_session,
        )
    assert chaos_service.get_status("high-error-rate") is None


def test_scenario_status_active_after_inject(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _skip_stream(monkeypatch)
    chaos_service.inject(
        scenario="high-error-rate",
        service_id=_service_id(db_session),  # type: ignore[arg-type]
        duration_seconds=60,
        db=db_session,
    )
    status = chaos_service.get_status("high-error-rate")
    assert status is not None
    assert status["active"] is True
    assert status["remaining_seconds"] > 0


def test_scenario_status_expires(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _skip_stream(monkeypatch)
    chaos_service.inject(
        scenario="memory-leak",
        service_id=_service_id(db_session),  # type: ignore[arg-type]
        duration_seconds=1,
        db=db_session,
    )
    time.sleep(1.2)
    status = chaos_service.get_status("memory-leak")
    assert status is None


def test_no_scenario_when_not_started() -> None:
    assert chaos_service.get_status("high-error-rate") is None


def test_drive_stream_failure_publishes_event_and_clears_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service_id = uuid4()

    class FakeDb:
        def close(self) -> None:
            pass

    class FailingService:
        def __init__(self, db) -> None:
            pass

        def ingest(self, **kwargs) -> None:
            raise RuntimeError("ingest failed")

    published: list[tuple[str, dict]] = []

    def _capture(event: str, payload: dict) -> bool:
        published.append((event, payload))
        return True

    monkeypatch.setattr(chaos_service, "SessionLocal", lambda: FakeDb())
    monkeypatch.setattr(
        chaos_service, "MetricSnapshotService", FailingService
    )
    monkeypatch.setattr(chaos_service, "publish_event", _capture)
    chaos_service.redis_client.setex(
        chaos_service._key("high-error-rate"), 60, "{}"
    )

    chaos_service._drive_stream("high-error-rate", service_id)

    assert len(published) == 1
    event, payload = published[0]
    assert event == chaos_service.CHAOS_INJECT_FAILED
    assert payload["scenario"] == "high-error-rate"
    assert payload["service_id"] == str(service_id)
    assert "ingest failed" in payload["error"]
    assert chaos_service.get_status("high-error-rate") is None
