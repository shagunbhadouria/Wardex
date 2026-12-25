"""Tests for WebSocket dashboard auth via fixed subprotocol names."""

import logging
import time
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt
from starlette.websockets import WebSocketDisconnect

from app.auth import jwt_service
from app.config import settings
from app.realtime import routes
from app.realtime.routes import (
    WS_ACCEPT_SUBPROTOCOL,
    WS_POLICY_VIOLATION,
    WS_TOKEN_SUBPROTOCOL_PREFIX,
    router,
)
from app.shared.logging import RedactQuerySecretsFilter


class _FakePubSub:
    async def subscribe(self, channel: str) -> None:
        return None

    async def close(self) -> None:
        return None


class _FakeRedis:
    def pubsub(self) -> _FakePubSub:
        return _FakePubSub()

    async def aclose(self) -> None:
        return None


@pytest.fixture()
def ws_app() -> FastAPI:
    test_app = FastAPI()
    test_app.include_router(router)
    return test_app


@pytest.fixture(autouse=True)
def _stub_redis_and_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        routes.aioredis.Redis, "from_url", lambda *a, **k: _FakeRedis()
    )
    monkeypatch.setattr(routes, "stream_events", AsyncMock(return_value=None))


def _offered(token: str) -> list[str]:
    return [WS_ACCEPT_SUBPROTOCOL, f"{WS_TOKEN_SUBPROTOCOL_PREFIX}{token}"]


def _assert_rejected(
    client: TestClient,
    *,
    path: str = "/ws/dashboard",
    subprotocols: list[str] | None = None,
) -> None:
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(path, subprotocols=subprotocols):
            pass
    assert exc_info.value.code == WS_POLICY_VIOLATION


def test_valid_token_connects_with_fixed_subprotocol(ws_app: FastAPI) -> None:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    with TestClient(ws_app).websocket_connect(
        "/ws/dashboard", subprotocols=_offered(token)
    ) as ws:
        assert ws.accepted_subprotocol == WS_ACCEPT_SUBPROTOCOL
        assert token not in (ws.accepted_subprotocol or "")


def test_missing_token_is_rejected(ws_app: FastAPI) -> None:
    _assert_rejected(TestClient(ws_app), subprotocols=[WS_ACCEPT_SUBPROTOCOL])


def test_no_subprotocol_is_rejected(ws_app: FastAPI) -> None:
    _assert_rejected(TestClient(ws_app))


def test_invalid_token_is_rejected(ws_app: FastAPI) -> None:
    _assert_rejected(
        TestClient(ws_app), subprotocols=_offered("not-a-real-jwt")
    )


def test_expired_token_is_rejected(ws_app: FastAPI) -> None:
    claims: dict[str, Any] = {
        "sub": str(uuid4()),
        "role": "engineer",
        "type": "access",
        "jti": "expired",
        "iat": int(time.time()) - 1000,
        "exp": int(time.time()) - 10,
    }
    token = jwt.encode(claims, settings.JWT_PRIVATE_KEY, algorithm="RS256")
    _assert_rejected(TestClient(ws_app), subprotocols=_offered(token))


def test_refresh_token_is_rejected(ws_app: FastAPI) -> None:
    token, _jti, _exp = jwt_service.create_refresh_token(
        user_id=uuid4(), role="engineer"
    )
    _assert_rejected(TestClient(ws_app), subprotocols=_offered(token))


def test_old_query_token_is_rejected(ws_app: FastAPI) -> None:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    _assert_rejected(
        TestClient(ws_app),
        path=f"/ws/dashboard?token={token}",
    )


def test_missing_fixed_protocol_is_rejected(ws_app: FastAPI) -> None:
    token = jwt_service.create_access_token(user_id=uuid4(), role="engineer")
    _assert_rejected(
        TestClient(ws_app),
        subprotocols=[f"{WS_TOKEN_SUBPROTOCOL_PREFIX}{token}"],
    )


def test_filter_redacts_token_query_values() -> None:
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "WebSocket %s" [accepted]',
        (
            "127.0.0.1:1234",
            "/ws/dashboard?token=secret.jwt.value&refresh_token=r2&x=1",
        ),
        None,
    )
    assert RedactQuerySecretsFilter().filter(record) is True
    message = record.getMessage()
    assert "secret.jwt.value" not in message
    assert "r2" not in message
    assert "token=<redacted>" in message
    assert "refresh_token=<redacted>" in message
    assert "x=1" in message
