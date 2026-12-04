"""Tests for Celery app wiring."""

from pathlib import Path
from unittest.mock import patch

from app import celery_app
from app.config import settings


def test_task_time_limit_comes_from_settings() -> None:
    assert celery_app.celery.conf.task_time_limit == (
        settings.CELERY_TASK_TIME_LIMIT_SECONDS
    )


def test_worker_logs_error_when_models_missing() -> None:
    with (
        patch.object(
            celery_app,
            "missing_model_artifacts",
            return_value=[Path("models/x.joblib")],
        ),
        patch.object(celery_app, "logger") as log,
    ):
        celery_app.warn_if_models_missing()
    assert log.error.call_args.args[0] == "worker.models_missing"
    assert log.error.call_args.kwargs["missing"] == ["models/x.joblib"]


def test_worker_is_quiet_when_models_present() -> None:
    with (
        patch.object(celery_app, "missing_model_artifacts", return_value=[]),
        patch.object(celery_app, "logger") as log,
    ):
        celery_app.warn_if_models_missing()
    log.error.assert_not_called()
