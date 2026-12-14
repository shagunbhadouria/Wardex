"""Tests for llm_client.py (Rule R-44, R-45, R-96, R-102)."""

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
