"""Application-wide named constants (Rule R-34)."""

# Anomaly Detection & ML Defaults
ANOMALY_THRESHOLD: float = -0.1
CONFIDENCE_GATE_THRESHOLD: float = 0.82
MIN_HEALING_SUCCESSES: int = 3
MAX_RETRY_ATTEMPTS: int = 3

# LLM (Phase 7). Model ids deliberately do NOT live here any more: the
# previous GROQ_MODEL_FAST/SMART constants duplicated app.config's
# settings and went stale independently. One source of truth (settings),
# which is what lets a provider switch be an env change only.
#
# The placeholder key that means "no real LLM configured" — compared by
# app.config's production validator, GET /health's llm check, and the
# LLM client's primary-provider check.
LLM_MOCK_API_KEY: str = "mock_key_for_dev"

# Redis pub/sub channel carrying every WebSocket dashboard event
# (Blueprint v2 2.4 events; published by Celery workers, consumed by the
# /ws/dashboard endpoint in app.realtime.routes so a separate process can
# emit to a connected client).
DASHBOARD_EVENTS_CHANNEL: str = "sentinelai:events"

# Cache TTLs (seconds)
CACHE_TTL_DEFAULT: int = 300
CACHE_TTL_HEALTH: int = 60
CACHE_TTL_CELERY_HEALTH: int = 60
JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

# RBAC Roles (Blueprint v2 Section 2.5) — VARCHAR on the users table, not
# a Postgres ENUM (see app/auth/models.py's docstring for why), but never
# compared as raw string literals in business logic (Rule R-35).
ROLE_ADMIN: str = "admin"
ROLE_ENGINEER: str = "engineer"
ROLE_SERVICE_AGENT: str = "service_agent"

# Redis key prefix for blacklisted refresh tokens — Blueprint v2 Section
# 2.5: "refresh token ... stored in Redis with blacklist support".
REFRESH_TOKEN_BLACKLIST_PREFIX: str = "refresh_blacklist:"

# High Risk Actions that NEVER auto-execute (Rule R-100 / Blueprint v2 Section 2.3)
HIGH_RISK_ACTIONS: set[str] = {
    "database_restart",
    "network_config_change",
}
