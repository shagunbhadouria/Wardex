"""Types, constants and retry maths for the LLM client (5.5).

Split from app.incident_analysis.llm_client to keep both files under the
300-line limit (R-16). Nothing here performs I/O — these are the shapes and
error taxonomy the client, the graph and the tests all share.
"""

from dataclasses import dataclass
from typing import Optional

from app.config import settings

#: The per-call output cap moved to settings.LLM_MAX_COMPLETION_TOKENS
#: (LLM-001): reasoning models spend part of the budget on hidden
#: `reasoning_content`, so a fixed 900 truncated their JSON and pushed the
#: incident onto the rule-based fallback.

#: A provider's Retry-After header is honored, but never for longer than
#: this — a 10-minute header would otherwise blow the pipeline's whole
#: wall-clock budget inside one sleep. The task's remaining deadline is
#: enforced by the graph, not by trusting the provider.
MAX_RETRY_AFTER_SECONDS = 30.0

MODEL_ROLE_FAST = "fast"
MODEL_ROLE_SMART = "smart"


class LlmError(Exception):
    """Base class for every LLM failure mode."""


class LlmUnavailableError(LlmError):
    """No provider could serve the request (network, auth, total outage)."""


class LlmTimeoutError(LlmUnavailableError):
    """The request timed out — retryable, then falls through to fallback."""


class LlmHttpError(LlmError):
    """A provider answered with an error status code."""

    def __init__(self, status_code: int, message: str, retry_after: Optional[str]):
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code
        self.retry_after = retry_after

    @property
    def retryable(self) -> bool:
        """429 and 5xx are worth retrying; 401/403/404/422 are not.

        404 matters most here: hosted providers retire model ids often, and
        retrying a retired model just burns the incident's call budget
        before falling back (5.5).
        """
        return self.status_code == 429 or self.status_code >= 500


@dataclass(frozen=True)
class LlmResult:
    """One successful completion, with the usage the provider reported."""

    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


@dataclass(frozen=True)
class ProviderConfig:
    """Everything needed to call one OpenAI-compatible provider."""

    name: str
    base_url: str
    api_key: Optional[str]
    model: str


def retry_delay_seconds(exc: Exception, attempt: int) -> float:
    """Retry-After when the provider sent one, else exponential backoff.

    Only a numeric Retry-After is honored: the HTTP-date form is legal but
    rare, and parsing a date we can't validate is worse than falling back to
    our own configured backoff (R-38).
    """
    if isinstance(exc, LlmHttpError) and exc.retry_after:
        try:
            return min(float(exc.retry_after), MAX_RETRY_AFTER_SECONDS)
        except ValueError:
            pass
    return float(settings.LLM_RETRY_BASE_DELAY_SECONDS * (2**attempt))
