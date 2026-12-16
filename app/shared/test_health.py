"""Tests for app.shared.health (Rule R-44, R-89).

Verifies actual behavior against real DB/Redis in the test environment
(these are integration-style checks by nature — a health check that's
mocked to always say "healthy" tests nothing, per R-45), plus the
failure-path behavior against an unreachable target.
"""

from unittest.mock import MagicMock, patch

from app.shared.health import (
    _celery_status_cache,
    _llm_status_cache,
    check_celery,
    check_database,
    check_llm,
    check_redis,
    get_service_health,
)


def setup_function() -> None:
    _celery_status_cache.clear()
    _llm_status_cache.clear()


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


def test_get_service_health_returns_all_five_keys() -> None:
    result = get_service_health()

    assert set(result.keys()) == {"api", "db", "redis", "celery", "llm"}
    assert result["api"] == "healthy"


def test_check_llm_not_configured_with_mock_key() -> None:
    _llm_status_cache.clear()
    with patch("app.shared.llm_probe.is_llm_configured", return_value=False):
        assert check_llm() == "not_configured"


def test_check_llm_healthy_with_fake_probe() -> None:
    _llm_status_cache.clear()
    with patch("app.shared.llm_probe.list_models", return_value=["m1"]):
        with patch("app.shared.llm_probe.is_llm_configured", return_value=True):
            assert check_llm() == "healthy"


def test_check_llm_unhealthy_with_fake_probe() -> None:
    _llm_status_cache.clear()
    from app.shared.llm_probe import LlmProbeError

    with patch("app.shared.llm_probe.list_models", side_effect=LlmProbeError("boom")):
        with patch("app.shared.llm_probe.is_llm_configured", return_value=True):
            assert check_llm() == "unhealthy"


def test_check_llm_cached_for_60s() -> None:
    _llm_status_cache.clear()
    calls = {"n": 0}

    def fake_list_models(timeout_seconds=3.0):
        calls["n"] += 1
        return ["m1"]

    with patch("app.shared.llm_probe.is_llm_configured", return_value=True):
        with patch("app.shared.llm_probe.list_models", side_effect=fake_list_models):
            first = check_llm()
            second = check_llm()
            assert first == "healthy"
            assert second == "healthy"
            assert calls["n"] == 1
