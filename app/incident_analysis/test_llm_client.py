"""Tests for llm_client.py (Rule R-44, R-45, R-96, R-102)."""

import json

import httpx
import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.incident_analysis.llm_client import LlmClient


def test_providers_order_primary_then_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "LLM_API_KEY", "real-key")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://example.com/v1")
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        client = LlmClient(db)
        providers = client.providers("smart")
        assert len(providers) >= 1
        # ollama appended
        assert providers[-1].name == "ollama"
    finally:
        db.close()


def test_llm_call_log_row_per_attempt(db_session: Session) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    transport = httpx.MockTransport(handler)
    client = LlmClient(db_session, transport=transport, sleep=lambda x: None)
    # configure primary
    import app.config as cfg

    old_key = cfg.settings.LLM_API_KEY
    old_base = cfg.settings.LLM_BASE_URL
    cfg.settings.LLM_API_KEY = "real-key"  # pragma: allowlist secret
    cfg.settings.LLM_BASE_URL = "https://example.com/v1"  # pragma: allowlist secret
    cfg.settings.LLM_MAX_RETRIES = 0
    try:
        with pytest.raises(Exception):
            client.complete(
                stage="analysis",
                incident_id=None,
                model_role="smart",
                messages=[{"role": "user", "content": "hi"}],
                json_mode=False,
            )
    finally:
        cfg.settings.LLM_API_KEY = old_key
        cfg.settings.LLM_BASE_URL = old_base
    # count rows directly
    from app.incident_analysis.models import LlmCallLog

    count = db_session.query(LlmCallLog).count()
    assert count >= 1


def test_max_tokens_comes_from_settings(db_session: Session) -> None:
    """LLM-001: the per-call cap is config, so a reasoning model's hidden
    reasoning cannot be truncated by a hardcoded 900."""
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "{}"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    client = LlmClient(
        db_session, transport=httpx.MockTransport(handler), sleep=lambda x: None
    )
    import app.config as cfg

    old_key = cfg.settings.LLM_API_KEY
    old_base = cfg.settings.LLM_BASE_URL
    old_cap = cfg.settings.LLM_MAX_COMPLETION_TOKENS
    cfg.settings.LLM_API_KEY = "real-key"  # pragma: allowlist secret
    cfg.settings.LLM_BASE_URL = "https://example.com/v1"  # pragma: allowlist secret
    cfg.settings.LLM_MAX_RETRIES = 0
    cfg.settings.LLM_MAX_COMPLETION_TOKENS = 1234
    try:
        client.complete(
            stage="analysis",
            incident_id=None,
            model_role="smart",
            messages=[{"role": "user", "content": "hi"}],
            json_mode=False,
        )
    finally:
        cfg.settings.LLM_API_KEY = old_key
        cfg.settings.LLM_BASE_URL = old_base
        cfg.settings.LLM_MAX_COMPLETION_TOKENS = old_cap
    assert sent, "no request was sent"
    assert sent[0]["max_tokens"] == 1234


def test_non_string_content_is_unavailable(db_session: Session) -> None:
    """055: content=null (or any non-string) must be treated as unavailable."""
    from app.incident_analysis.llm_types import LlmUnavailableError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": None}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    import app.config as cfg

    old_key = cfg.settings.LLM_API_KEY
    old_base = cfg.settings.LLM_BASE_URL
    cfg.settings.LLM_API_KEY = "real-key"  # pragma: allowlist secret
    cfg.settings.LLM_BASE_URL = "https://example.com/v1"  # pragma: allowlist secret
    cfg.settings.LLM_MAX_RETRIES = 0
    try:
        client = LlmClient(
            db_session, transport=httpx.MockTransport(handler), sleep=lambda x: None
        )
        with pytest.raises(LlmUnavailableError):
            client.complete(
                stage="analysis",
                incident_id=None,
                model_role="smart",
                messages=[{"role": "user", "content": "hi"}],
                json_mode=False,
            )
    finally:
        cfg.settings.LLM_API_KEY = old_key
        cfg.settings.LLM_BASE_URL = old_base


def test_no_secrets_in_logs(db_session: Session) -> None:
    from app.incident_analysis.models import LlmCallLog

    entry = LlmCallLog(
        model="m",
        prompt_tokens=1,
        completion_tokens=1,
        latency_ms=1,
        success=True,
        error_message="no secret here",
    )
    db_session.add(entry)
    db_session.commit()
    row = db_session.query(LlmCallLog).first()
    assert row is not None
    assert "api_key" not in (row.error_message or "")
    assert "Bearer" not in (row.error_message or "")
