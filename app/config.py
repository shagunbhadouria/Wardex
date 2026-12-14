"""Configuration and environment settings validation (Rule R-19, R-36)."""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Placeholder values that are fine in dev/test but must never be present
# in a production start. Keeping them as defaults instead of required
# fields avoids forcing every contributor to hold real Google OAuth /
# JWT / LLM credentials just to run the app locally. LLM_MOCK_API_KEY
# lives in app.shared.constants so the health check, the LLM client and
# this validator all compare against one value (Phase 7).
_DEV_ONLY_PLACEHOLDERS = {
    "LLM_API_KEY": "mock_key_for_dev",
    "GOOGLE_CLIENT_ID": "",
    "GOOGLE_CLIENT_SECRET": "",
    "JWT_PRIVATE_KEY": "",
    "JWT_PUBLIC_KEY": "",
    "GITHUB_WEBHOOK_SECRET": "",
    "METRICS_API_KEY": "",
}


class Settings(BaseSettings):
    """Application Settings validated from environment variables."""

    # Environment
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    FRONTEND_URL: str = "http://localhost:3000"

    # Datastores
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/sentinelai"
    REDIS_URL: str = "redis://localhost:6379/0"

    # LLM & AI Providers (Phase 7). Provider-agnostic by design (R-12):
    # app.incident_analysis.llm_client speaks the OpenAI-compatible
    # chat-completions HTTP API, so pointing these at Groq, Ollama's
    # OpenAI-compatible endpoint, or any other compatible host is an env
    # change only. Model ids are NEVER trusted to still exist — the smoke
    # script validates them against GET {LLM_BASE_URL}/models, and the
    # client treats HTTP 404 (model not found) as a non-retryable failure.
    LLM_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    LLM_API_KEY: str = "mock_key_for_dev"
    LLM_MODEL_FAST: str = "meta/llama-3.1-8b-instruct"
    LLM_MODEL_SMART: str = "meta/llama-3.3-70b-instruct"
    LLM_TIMEOUT_SECONDS: int = 30
    LLM_MAX_RETRIES: int = 2
    # Output-token cap per call (LLM-001). Config, not a constant: reasoning
    # models spend part of this budget on hidden reasoning before they emit
    # the JSON, so a cap sized for a plain chat model truncates their answer
    # and the incident falls back to rule-based for no real reason.
    LLM_MAX_COMPLETION_TOKENS: int = 2000
    # Backoff base for 429/5xx/timeout retries (provider Retry-After is
    # honored when present, capped in llm_client.MAX_RETRY_AFTER_SECONDS).
    LLM_RETRY_BASE_DELAY_SECONDS: float = 2.0
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"

    # Incident analysis (Phase 7). The confirmation rule, evidence
    # windows and Guard threshold are all config, not hardcoded (R-34,
    # R-38) — see CHANGELOG.md's Phase 7 Decision Register entries.
    INCIDENT_CONFIRMATION_COUNT: int = 2
    INCIDENT_CONFIRMATION_WINDOW_SECONDS: int = 120
    INCIDENT_ANALYSIS_TIMEOUT_SECONDS: int = 55
    EVIDENCE_RECENT_SNAPSHOT_LIMIT: int = 10
    EVIDENCE_BASELINE_WINDOW_MINUTES: int = 60
    EVIDENCE_DEPLOYMENT_LOOKBACK_MINUTES: int = 60
    CORRELATION_GUARD_MIN_DEVIATION_PCT: float = 25.0

    # Auth & Security
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    JWT_PRIVATE_KEY: str = ""
    JWT_PUBLIC_KEY: str = ""
    GITHUB_WEBHOOK_SECRET: str = ""
    # TECH DEBT: AUTH-002 — shared single-key metrics auth, see
    # app/auth/dependencies.py's require_api_key docstring for why (no
    # per-service api_key_hash column exists on the services table yet).
    METRICS_API_KEY: str = ""

    # ML & Detection Settings
    ANOMALY_THRESHOLD: float = -0.1

    # Celery retry policy (R-38: retry counts/timeouts are config, never
    # hardcoded). Delay doubles each attempt: base * 2**retries.
    CELERY_MAX_RETRIES: int = 3
    CELERY_RETRY_BASE_DELAY_SECONDS: int = 5
    CELERY_TASK_TIME_LIMIT_SECONDS: int = 300

    # Safety Gates (Rule R-100)
    CONFIDENCE_GATE_THRESHOLD: float = 0.82
    MIN_HEALING_SUCCESSES: int = 3
    # How long after an executed remediation the recovery check waits before
    # it decides success (Blueprint 2.3: "service recovered within 15
    # minutes"). Config, not a literal (R-38).
    HEALING_RECOVERY_CHECK_SECONDS: int = 900

    # Alerts
    SLACK_WEBHOOK_URL: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def fail_fast_on_production_placeholders(self) -> "Settings":
        """Refuses to start in production with dev-only placeholder secrets (R-36).

        Dev and test may run with empty/mock secrets since nothing reads
        them yet. Production must not: this is the actual "app refuses
        to start with missing values" behavior Blueprint v2 Section 2.5
        promises but the previous version of this file never enforced.
        """
        if self.ENVIRONMENT != "production":
            return self

        unset = [
            field
            for field, placeholder in _DEV_ONLY_PLACEHOLDERS.items()
            if getattr(self, field) == placeholder
        ]
        if unset:
            raise ValueError(
                "Missing required env var(s) for production: "
                f"{', '.join(unset)}. Set real values in the production "
                "environment — see .env.example for the expected shape."
            )
        return self


@lru_cache()
def get_settings() -> Settings:
    """Returns cached singleton application settings."""
    return Settings()


settings = get_settings()
