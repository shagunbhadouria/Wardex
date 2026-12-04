"""Tests for the shared Celery retry-or-fail helper (R-88, R-38, R-41)."""

from unittest.mock import MagicMock

import pytest
from celery.exceptions import MaxRetriesExceededError, Retry
from kombu.exceptions import OperationalError

from app.config import settings
from app.shared.celery_retry import backoff_seconds, dispatch_task, retry_or_fail


def _task(retries: int, exhausted: bool) -> MagicMock:
    task = MagicMock()
    task.request.retries = retries
    task.MaxRetriesExceededError = MaxRetriesExceededError
    task.retry.side_effect = MaxRetriesExceededError() if exhausted else Retry()
    return task


def test_backoff_is_exponential_from_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "CELERY_RETRY_BASE_DELAY_SECONDS", 5)
    assert [backoff_seconds(n) for n in range(3)] == [5, 10, 20]


def test_raises_retry_while_retries_remain() -> None:
    task = _task(retries=1, exhausted=False)
    with pytest.raises(Retry):
        retry_or_fail(task, ValueError("db down"), "x.failed", snapshot_id=1)
    assert task.retry.call_args.kwargs["countdown"] == backoff_seconds(1)


def test_returns_failure_result_when_retries_exhausted() -> None:
    task = _task(retries=3, exhausted=True)
    result = retry_or_fail(task, ValueError("db down"), "x.failed", snapshot_id=7)
    assert result == {"snapshot_id": 7, "status": "failed_permanently"}


def test_dispatch_task_enqueues_and_returns_true() -> None:
    task = MagicMock()
    assert dispatch_task(task, 5, event="x.dispatch_failed") is True
    task.delay.assert_called_once_with(5)


def test_dispatch_task_swallows_broker_outage_and_returns_false() -> None:
    task = MagicMock()
    task.delay.side_effect = OperationalError("broker down")
    assert dispatch_task(task, 5, event="x.dispatch_failed", snapshot_id=5) is False
