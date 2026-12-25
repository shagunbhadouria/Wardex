"""Real-time dashboard events over WebSocket (Blueprint v2 2.4).

Architecture: Celery workers publish JSON events to a Redis channel
(app.shared.events); this endpoint subscribes and forwards them to
connected clients. Redis is the pub/sub layer because the analysis runs in
a different process from the API (Blueprint 2.2) — an in-process connection
registry simply would not see the worker's events.

Authentication: the existing JWT access token is passed in the
`Sec-WebSocket-Protocol` handshake header because browsers cannot set an
`Authorization` header on a WebSocket handshake. The client offers the
fixed `wardex` protocol and `wardex.token.<jwt>`. The server validates the
JWT before accepting, accepts with the fixed `wardex` name only (never the
token), and rejects a missing, invalid, expired or wrong-type token with
close code 1008 (policy violation) before anything is sent, matching the
"authenticate on connect" requirement (5.7). The old `?token=` query
method is not accepted.
"""

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.auth import jwt_service
from app.config import settings
from app.shared.constants import DASHBOARD_EVENTS_CHANNEL
from app.shared.errors import UnauthorizedError
from app.shared.logging import logger

router = APIRouter(tags=["Realtime"])

#: RFC 6455 "policy violation" — used for unauthenticated sockets.
WS_POLICY_VIOLATION = 1008

#: Fixed, non-secret subprotocol the server selects in its handshake reply.
WS_ACCEPT_SUBPROTOCOL = "wardex"

#: Client subprotocol name that carries the access token.
WS_TOKEN_SUBPROTOCOL_PREFIX = "wardex.token."

#: How long to wait for one pub/sub message before looping again. Keeps the
#: task responsive to cancellation/disconnect without busy-waiting.
SUBSCRIPTION_POLL_SECONDS = 1.0


def extract_token(websocket: WebSocket) -> str | None:
    """Returns the token from the `wardex.token.<jwt>` subprotocol, if any."""
    protocols: list[str] = websocket.scope.get("subprotocols", [])
    for protocol in protocols:
        if protocol.startswith(WS_TOKEN_SUBPROTOCOL_PREFIX):
            return protocol[len(WS_TOKEN_SUBPROTOCOL_PREFIX):]
    return None


def token_is_valid(token: str | None) -> bool:
    """Verifies the access token without raising (websockets close, not 401)."""
    if not token:
        return False
    try:
        jwt_service.decode_token(token, expected_type="access")
    except UnauthorizedError:
        return False
    return True


async def stream_events(websocket: WebSocket, pubsub: object) -> None:
    """Forwards every pub/sub message to the client until disconnect.

    `pubsub` is typed loosely on purpose: redis.asyncio's PubSub type is
    awkward to construct in tests, and this function only needs
    `get_message`. Narrows the surface to exactly what is used.
    """
    try:
        while True:
            message = await pubsub.get_message(  # type: ignore[attr-defined]
                ignore_subscribe_messages=True,
                timeout=SUBSCRIPTION_POLL_SECONDS,
            )
            if message is None:
                continue
            data = message.get("data")
            if data is None:
                continue
            await websocket.send_text(data)
    except WebSocketDisconnect:
        logger.info("ws.dashboard_disconnected")
    except Exception as exc:  # noqa: BLE001 — redis loss must close cleanly
        logger.error("ws.dashboard_stream_failed", error=str(exc))
        await websocket.close(code=1011)


@router.websocket("/ws/dashboard")
async def dashboard_events(websocket: WebSocket) -> None:
    """Live dashboard stream: anomaly, analysis status, diagnosis, deploys."""
    protocols = websocket.scope.get("subprotocols", [])
    token = extract_token(websocket)
    if WS_ACCEPT_SUBPROTOCOL not in protocols or not token_is_valid(token):
        logger.warn("ws.dashboard_unauthorized")
        await websocket.close(code=WS_POLICY_VIOLATION)
        return

    await websocket.accept(subprotocol=WS_ACCEPT_SUBPROTOCOL)
    client = aioredis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    pubsub = client.pubsub()
    try:
        await pubsub.subscribe(DASHBOARD_EVENTS_CHANNEL)
        logger.info("ws.dashboard_connected", channel=DASHBOARD_EVENTS_CHANNEL)
        await stream_events(websocket, pubsub)
    finally:
        # Closing the subscription is not optional: a leaked pub/sub
        # connection keeps receiving forever and is a real memory/connection
        # leak in a long-lived API process.
        await pubsub.close()
        await client.aclose()
