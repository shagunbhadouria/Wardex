"""Structured logging setup using structlog (Rule R-42, R-NEW)."""

import logging
import re
import sys

import structlog

#: Masks credentials passed as query parameters (`token=`, `refresh_token=`)
#: in any standard-logging record, including uvicorn's access and error logs.
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&;\s\"']?)((?:access_)?token|refresh_token)=([^&\s\"']+)"
)


class RedactQuerySecretsFilter(logging.Filter):
    """Replaces query-string token values with `<redacted>` before output."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 — never break logging on bad args
            return True
        redacted = _QUERY_SECRET_RE.sub(r"\1\2=<redacted>", message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def install_query_secret_redaction() -> None:
    """Attaches the redaction filter to root and uvicorn loggers/handlers."""
    redaction_filter = RedactQuerySecretsFilter()
    loggers = [
        logging.getLogger(),
        logging.getLogger("uvicorn"),
        logging.getLogger("uvicorn.access"),
        logging.getLogger("uvicorn.error"),
    ]
    for target_logger in loggers:
        if not any(
            isinstance(existing, RedactQuerySecretsFilter)
            for existing in target_logger.filters
        ):
            target_logger.addFilter(redaction_filter)
        for handler in target_logger.handlers:
            if not any(
                isinstance(existing, RedactQuerySecretsFilter)
                for existing in handler.filters
            ):
                handler.addFilter(redaction_filter)


def setup_logging(log_level: str = "INFO") -> None:
    """Configure structured logging with standardized fields and formatters."""
    level = getattr(logging, log_level.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=level,
    )
    install_query_secret_redaction()

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


# Export standard logger
logger = structlog.get_logger("sentinelai")
