"""Rate limiting (Blueprint v2 Section 2.4's per-endpoint rate limit
column, Rule R-32).

Redis-backed (storage_uri=settings.REDIS_URL), not in-memory — an
in-memory limiter's counters are per-process and would silently reset
or diverge across multiple uvicorn/gunicorn workers, undermining the
whole point of a rate limit. Matches Blueprint v2 Section 2.2's Redis
role: "Celery broker + WebSocket pub/sub + query cache in one service"
— rate-limit counters are one more thing that service already backs.

Keyed by remote address by default (get_remote_address) — sufficient
for the JWT-authenticated and API-key endpoints too, since a stricter
per-user/per-key key function is not specified anywhere in the locked
contract (2.4 only states the numeric limit per endpoint, not the
partitioning key), and IP-based limiting is the standard default this
library ships with for exactly that reason.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings

limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=settings.REDIS_URL,
)
