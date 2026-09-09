"""Shared Redis client (Rule R-19: single source of truth for connections).

Mirrors app.database's pattern — one client built from settings.REDIS_URL,
imported wherever Redis is needed (refresh-token blacklist here; Celery
broker/backend and WebSocket pub/sub reuse the same URL elsewhere, per
Blueprint v2 Section 2.2's "Redis 7 ... Celery broker + WebSocket pub/sub
+ query cache in one service").

Sync client, not async — matches the rest of this codebase (SQLAlchemy
sessions via Depends(get_db) are sync, not asyncpg/async sessions), so
FastAPI route handlers stay consistent about which parts of a request
are actually async.
"""

import redis

from app.config import settings

redis_client: redis.Redis = redis.Redis.from_url(
    settings.REDIS_URL, decode_responses=True
)


def get_redis() -> redis.Redis:
    """FastAPI dependency returning the shared Redis client.

    A thin function (not a generator like get_db) because redis-py's
    connection pool handles pooling/reuse internally — there's no
    per-request session object to open and close, unlike a SQLAlchemy
    Session.
    """
    return redis_client
