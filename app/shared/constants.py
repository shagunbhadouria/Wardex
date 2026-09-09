"""Application-wide named constants (Rule R-34)."""

# Anomaly Detection & ML Defaults
ANOMALY_THRESHOLD: float = -0.1
CONFIDENCE_GATE_THRESHOLD: float = 0.82
MIN_HEALING_SUCCESSES: int = 3
MAX_RETRY_ATTEMPTS: int = 3

# Groq Model IDs
GROQ_MODEL_FAST: str = "llama-3.1-8b-instant"
GROQ_MODEL_SMART: str = "llama-3.1-70b-versatile"

# Cache TTLs (seconds)
CACHE_TTL_DEFAULT: int = 300
CACHE_TTL_HEALTH: int = 60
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
