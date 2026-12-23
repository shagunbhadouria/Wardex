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

from typing import Any, Callable, Optional

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.config import settings


class _FailOpenLimiter(Limiter):
    """Limiter that keeps serving when its Redis storage is down (BUG-035).

    slowapi 0.1.10 swallows the storage error, but its route decorator then
    reads request.state.view_rate_limit AFTER the handler ran. That attribute
    only exists when the check succeeded, so the handler's work was committed
    and the client still got a 500. Pre-setting it to None makes the late read
    safe (_inject_headers ignores None). Pinned: requirements.txt slowapi==0.1.10.
    """

    def _check_request_limit(
        self,
        request: Request,
        endpoint_func: Optional[Callable[..., Any]],
        in_middleware: bool = True,
    ) -> None:
        request.state.view_rate_limit = None
        super()._check_request_limit(request, endpoint_func, in_middleware)


limiter = _FailOpenLimiter(
    key_func=get_remote_address,
    storage_uri=settings.REDIS_URL,
    # BUG-035: fail open. With Redis down the limiter raised inside the global
    # middleware, so EVERY route (even /health) returned 500. Per CR-02 a full
    # outage outranks a temporary loss of rate limiting; limits resume when
    # Redis returns.
    swallow_errors=True,
)
