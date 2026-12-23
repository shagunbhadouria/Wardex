from app.celery_app import celery


def test_visibility_timeout_exceeds_task_time_limit():
    visibility = celery.conf.broker_transport_options["visibility_timeout"]
    assert visibility > celery.conf.task_time_limit


def test_lost_worker_tasks_are_redelivered_not_acked():
    assert celery.conf.task_reject_on_worker_lost is True
