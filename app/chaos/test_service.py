"""Tests for chaos service logic (Rule R-44, Phase 11)."""

import time
from uuid import uuid4

import pytest

from app.chaos import service as chaos_service


@pytest.fixture(autouse=True)
def _clear_chaos():
    chaos_service.clear_all()
    yield
    chaos_service.clear_all()


def test_inject_high_error_rate_returns_scenario_id() -> None:
    result = chaos_service.inject(
        scenario="high-error-rate",
        service_id=uuid4(),
        duration_seconds=60,
    )
    assert result["scenario_id"] == "high-error-rate"
    assert result["started_at"] > 0


def test_inject_memory_leak_returns_scenario_id() -> None:
    result = chaos_service.inject(
        scenario="memory-leak",
        service_id=uuid4(),
        duration_seconds=60,
    )
    assert result["scenario_id"] == "memory-leak"


def test_inject_unknown_scenario_raises() -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        chaos_service.inject(
            scenario="cpu-doom",
            service_id=uuid4(),
            duration_seconds=60,
        )


def test_scenario_status_active_after_inject() -> None:
    chaos_service.inject(
        scenario="high-error-rate",
        service_id=uuid4(),
        duration_seconds=60,
    )
    status = chaos_service.get_status("high-error-rate")
    assert status is not None
    assert status["active"] is True
    assert status["remaining_seconds"] > 0


def test_scenario_status_expires() -> None:
    chaos_service.inject(
        scenario="memory-leak",
        service_id=uuid4(),
        duration_seconds=1,
    )
    time.sleep(1.2)
    chaos_service._cancel("memory-leak")
    status = chaos_service.get_status("memory-leak")
    assert status is None


def test_no_scenario_when_not_started() -> None:
    assert chaos_service.get_status("high-error-rate") is None
