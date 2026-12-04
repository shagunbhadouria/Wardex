"""Tests for app.shared.health (Rule R-44, R-89).

Verifies actual behavior against real DB/Redis in the test environment
(these are integration-style checks by nature — a health check that's
mocked to always say "healthy" tests nothing, per R-45), plus the
failure-path behavior against an unreachable target.
"""

from unittest.mock import MagicMock, patch

from app.shared.health import (
    check_celery,
    check_database,
    check_redis,
    get_service_health,
)


def test_check_database_healthy_against_real_test_db() -> None:
    assert check_database() == "healthy"


def test_check_database_unhealthy_on_connection_failure() -> None:
    with patch(
        "app.shared.health.SessionLocal", side_effect=Exception("connection refused")
    ):
        assert check_database() == "unhealthy"


def test_check_redis_unhealthy_on_connection_failure() -> None:
    with patch("app.shared.health.redis_client.ping", side_effect=Exception("refused")):
        assert check_redis() == "unhealthy"


def test_check_redis_unhealthy_when_ping_returns_false() -> None:
    with patch("app.shared.health.redis_client.ping", return_value=False):
        assert check_redis() == "unhealthy"


def test_check_celery_healthy_when_worker_responds() -> None:
    mock_control = MagicMock()
    mock_control.ping.return_value = [{"worker@host": {"ok": "pong"}}]
    with patch("app.shared.health.celery.control", mock_control):
        assert check_celery() == "healthy"


def test_check_celery_unhealthy_when_no_worker_responds() -> None:
    mock_control = MagicMock()
    mock_control.ping.return_value = []
    with patch("app.shared.health.celery.control", mock_control):
        assert check_celery() == "unhealthy"


def test_check_celery_unhealthy_on_broker_error() -> None:
    mock_control = MagicMock()
    mock_control.ping.side_effect = Exception("broker unreachable")
    with patch("app.shared.health.celery.control", mock_control):
        assert check_celery() == "unhealthy"


def test_get_service_health_returns_all_four_keys() -> None:
    result = get_service_health()

    assert set(result.keys()) == {"api", "db", "redis", "celery"}
    assert result["api"] == "healthy"
