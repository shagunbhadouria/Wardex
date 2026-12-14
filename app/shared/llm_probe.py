"""Provider-neutral LLM configuration check and reachability probe.

Two consumers: GET /health (a cheap "can we reach the LLM API at all?")
and app.incident_analysis.llm_client (whether a real primary provider is
configured). Both need the same definition of "configured" and the same
models-list call, so both live here rather than being written twice and
drifting apart.

Deliberately in `shared`: this probes an external API and imports nothing
from any feature, so `shared.health` can use it without creating the
upward dependency R-48 forbids.
"""

import httpx

from app.config import settings
from app.shared.constants import LLM_MOCK_API_KEY

#: /health must stay fast, so this probe uses a much shorter timeout than a
#: real completion call does.
PROBE_TIMEOUT_SECONDS = 3.0


class LlmProbeError(Exception):
    """Any failure while probing the LLM provider's control endpoint."""


def is_llm_configured() -> bool:
    """False when no real key is set, i.e. the documented mock sentinel.

    An empty key also counts as unconfigured: Ollama needs no key, but the
    hosted primary provider cannot work without one, and pretending
    otherwise would produce a guaranteed 401 on every incident.
    """
    return settings.LLM_API_KEY not in ("", LLM_MOCK_API_KEY)


def list_models(timeout_seconds: float = PROBE_TIMEOUT_SECONDS) -> list[str]:
    """GET {LLM_BASE_URL}/models -> model ids, raising LlmProbeError.

    Raises one typed error for every failure mode so callers don't have to
    catch several httpx exception classes; the message keeps the cause.
    """
    url = f"{settings.LLM_BASE_URL.rstrip('/')}/models"
    headers = {"Authorization": f"Bearer {settings.LLM_API_KEY}"}
    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            response = client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise LlmProbeError(f"could not reach {url}: {exc}") from exc
    if response.status_code >= 400:
        raise LlmProbeError(f"HTTP {response.status_code} from {url}")
    try:
        body = response.json()
        return [str(item["id"]) for item in body.get("data", [])]
    except (ValueError, KeyError, TypeError) as exc:
        raise LlmProbeError(f"unexpected /models response shape: {exc}") from exc


def missing_configured_models(model_ids: list[str]) -> list[str]:
    """Configured fast/smart model ids the provider does not list.

    Model ids are never trusted to still exist (5.5): hosted providers
    retire them. The smoke script fails loudly on a missing id; /health
    still reports reachability only, since a retired model is a degraded
    configuration, not an outage.
    """
    return [
        model
        for model in (settings.LLM_MODEL_FAST, settings.LLM_MODEL_SMART)
        if model not in model_ids
    ]


def probe_status(timeout_seconds: float = PROBE_TIMEOUT_SECONDS) -> str:
    """ "not_configured" | "healthy" | "unhealthy" — never raises.

    "not_configured" short-circuits before any network call: with the mock
    sentinel key there is nothing to probe, and a fabricated "healthy"
    would be exactly the dishonest health check R-89 warns about.
    """
    if not is_llm_configured():
        return "not_configured"
    try:
        return "healthy" if list_models(timeout_seconds) else "unhealthy"
    except LlmProbeError:
        return "unhealthy"
