"""Celery application factory and task registry."""

from celery import Celery
from celery.signals import worker_ready

from app.config import settings
from app.shared.logging import logger
from app.shared.model_check import missing_model_artifacts

celery = Celery(
    "sentinelai",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    # Phase 5: task modules must be explicitly listed here or the
    # `sentinelai-worker` container (see docker-compose.yml) never
    # imports them and silently can't execute anything sent via
    # .delay() — it would just sit connected to Redis with an empty
    # task registry. autodiscover_tasks() (Django-style app scanning)
    # isn't used since this isn't a Django-shaped project layout;
    # explicit `include` is the plain, debuggable equivalent for a
    # feature-based FastAPI monolith (R-15).
    include=[
        "app.ingestion.tasks",
        "app.deployment_risk.tasks",
        # Phase 7: LangGraph incident analysis. Without this entry the
        # worker would receive `run_incident_analysis` messages it has no
        # registered task for, and every incident would stay `open`.
        "app.incident_analysis.tasks",
        # Phase 8: the 15-minute recovery verification that decides whether
        # an executed remediation actually worked (P8-1).
        "app.healing.tasks",
    ],
)

celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=settings.CELERY_TASK_TIME_LIMIT_SECONDS,
    worker_prefetch_multiplier=1,
    # BUG-028: a hard-killed worker leaves its acks_late message unacked. Under
    # Redis it is only redelivered after visibility_timeout (default 1 h), so the
    # incident would stay `analyzing` and block new incidents for the service.
    # Must exceed task_time_limit or a slow task would be delivered twice.
    task_reject_on_worker_lost=True,
    broker_transport_options={
        "visibility_timeout": settings.CELERY_TASK_TIME_LIMIT_SECONDS + 60
    },
)


@worker_ready.connect
def warn_if_models_missing(**_kwargs: object) -> None:
    """Without trained artifacts every scoring task is a logged no-op.
    Say so once, loudly, when the worker starts (not per task)."""
    missing = missing_model_artifacts()
    if missing:
        logger.error(
            "worker.models_missing",
            missing=[str(path) for path in missing],
            fix="run `make train-models` (or `make train-models-docker`)",
        )
