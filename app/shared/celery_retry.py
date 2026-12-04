"""Shared retry-or-fail handling for Celery tasks (R-88, R-38, R-41).

One implementation for every task module so retry behaviour cannot
drift between features. Counts and delays come from settings.
"""

from typing import Any

from celery import Task
from kombu.exceptions import OperationalError

from app.config import settings
from app.shared.logging import logger


def backoff_seconds(retries_so_far: int) -> int:
    """Exponential backoff: base * 2**retries."""
    return int(settings.CELERY_RETRY_BASE_DELAY_SECONDS * (2**retries_so_far))


def retry_or_fail(
    task: Task, exc: Exception, failure_event: str, **log_fields: Any
) -> dict[str, Any]:
    """Retries the task with backoff; once retries are exhausted logs a
    structured terminal failure and returns a failure result instead of
    raising, so Celery does not retry forever.

    Always raises (via task.retry) while retries remain, never swallows
    the original error (R-41).
    """
    try:
        raise task.retry(exc=exc, countdown=backoff_seconds(task.request.retries))
    except task.MaxRetriesExceededError:
        logger.error(
            failure_event,
            error=str(exc),
            retries=task.request.retries,
            **log_fields,
        )
        return {**log_fields, "status": "failed_permanently"}


def dispatch_task(task: Task, *args: Any, event: str, **log_fields: Any) -> bool:
    """Enqueues a task, treating an unreachable broker as a logged,
    non-fatal condition (R-41, R-88).

    The caller has usually already committed its row by this point, so
    raising would return a 500 for work that was in fact persisted and
    invite client retries that duplicate it. Returns True if enqueued.
    The row stays unscored until re-dispatched.
    """
    try:
        task.delay(*args)
    except OperationalError as exc:
        logger.error(event, error=str(exc), **log_fields)
        return False
    return True
