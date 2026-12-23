"""The only place in this codebase that talks to a language model (5.5).

Speaks the OpenAI-compatible chat-completions HTTP API with `httpx`
(already pinned). No OpenAI/NVIDIA/Groq SDK is used and no LangChain model
wrapper: switching provider is an env change (`LLM_BASE_URL`, `LLM_API_KEY`,
`LLM_MODEL_FAST|SMART`), which is the vendor-lock-in insurance R-12 wants.

Order of preference (5.5): primary provider -> Ollama -> caller's
rule-based fallback. This module implements the first two; the third lives
in app.incident_analysis.rule_based, so a total LLM outage still produces a
diagnosis.

Every HTTP attempt writes exactly one `llm_call_log` row (R-96), including
failures. Types/errors/retry maths: llm_types (R-16 line limit).
"""

import time
from typing import Any, Callable, Optional
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.incident_analysis.llm_log_repository import LlmCallLogRepository
from app.incident_analysis.llm_types import (
    MODEL_ROLE_FAST,
    LlmError,
    LlmHttpError,
    LlmResult,
    LlmTimeoutError,
    LlmUnavailableError,
    ProviderConfig,
    retry_delay_seconds,
)
from app.shared.llm_probe import is_llm_configured
from app.shared.logging import logger
from app.shared.metrics import record_llm_call


class LlmClient:
    """Provider-agnostic completion client with mandatory call logging."""

    def __init__(
        self,
        db: Session,
        *,
        transport: Optional[httpx.BaseTransport] = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._logs = LlmCallLogRepository(db)
        self._transport = transport
        self._sleep = sleep

    def providers(self, model_role: str) -> list[ProviderConfig]:
        """Primary first, then Ollama (5.5's fallback order)."""
        model = (
            settings.LLM_MODEL_FAST
            if model_role == MODEL_ROLE_FAST
            else settings.LLM_MODEL_SMART
        )
        chain: list[ProviderConfig] = []
        if is_llm_configured():
            chain.append(
                ProviderConfig(
                    name="primary",
                    base_url=settings.LLM_BASE_URL,
                    api_key=settings.LLM_API_KEY,
                    model=model,
                )
            )
        chain.append(
            ProviderConfig(
                name="ollama",
                base_url=f"{settings.OLLAMA_BASE_URL.rstrip('/')}/v1",
                api_key=None,
                model=settings.OLLAMA_MODEL,
            )
        )
        return chain

    def complete(
        self,
        *,
        stage: str,
        incident_id: Optional[UUID],
        model_role: str,
        messages: list[dict[str, str]],
        json_mode: bool = False,
        timeout_seconds: Optional[float] = None,
    ) -> LlmResult:
        """Tries each provider in order; raises LlmUnavailableError if all fail.

        Callers handle the exception by using the rule-based output, so this
        never returns a fabricated answer (R-07) and never swallows the
        reason: the last error is part of the raised message and every
        attempt is already in llm_call_log.
        """
        timeout = min(
            float(settings.LLM_TIMEOUT_SECONDS),
            timeout_seconds if timeout_seconds is not None else float("inf"),
        )
        errors: list[str] = []
        for provider in self.providers(model_role):
            try:
                return self._call_with_retries(
                    provider, messages, json_mode, timeout, stage, incident_id
                )
            except LlmError as exc:
                errors.append(f"{provider.name}: {exc}")
                logger.warn(
                    "llm.provider_failed",
                    provider=provider.name,
                    model=provider.model,
                    stage=stage,
                    error=str(exc),
                )
        raise LlmUnavailableError("all LLM providers failed — " + "; ".join(errors))

    def _call_with_retries(
        self,
        provider: ProviderConfig,
        messages: list[dict[str, str]],
        json_mode: bool,
        timeout: float,
        stage: str,
        incident_id: Optional[UUID],
    ) -> LlmResult:
        attempts = settings.LLM_MAX_RETRIES + 1
        last_error: Optional[LlmError] = None
        for attempt in range(attempts):
            try:
                return self._post(
                    provider, messages, json_mode, timeout, stage, incident_id
                )
            except LlmTimeoutError as exc:
                last_error = exc
            except LlmHttpError as exc:
                last_error = exc
                if not exc.retryable:
                    raise
            except LlmUnavailableError as exc:
                last_error = exc
            if attempt + 1 < attempts:
                self._sleep(retry_delay_seconds(last_error, attempt))
        assert last_error is not None  # loop always sets it before exiting
        raise last_error

    def _post(
        self,
        provider: ProviderConfig,
        messages: list[dict[str, str]],
        json_mode: bool,
        timeout: float,
        stage: str,
        incident_id: Optional[UUID],
    ) -> LlmResult:
        """One HTTP attempt: send, validate the shape, log the row."""
        url = f"{provider.base_url.rstrip('/')}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        payload: dict[str, Any] = {
            "model": provider.model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": settings.LLM_MAX_COMPLETION_TOKENS,
        }
        if json_mode:
            # Advisory only — the response is validated with Pydantic
            # regardless, because providers don't all honor this equally.
            payload["response_format"] = {"type": "json_object"}

        started = time.monotonic()
        try:
            with httpx.Client(timeout=timeout, transport=self._transport) as client:
                response = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            self._log_failure(
                stage, incident_id, provider.model, started, f"timeout: {exc}"
            )
            raise LlmTimeoutError(f"timed out after {timeout}s") from exc
        except httpx.RequestError as exc:
            self._log_failure(
                stage, incident_id, provider.model, started, f"request error: {exc}"
            )
            raise LlmUnavailableError(f"request error: {exc}") from exc

        if response.status_code >= 400:
            self._log_failure(
                stage,
                incident_id,
                provider.model,
                started,
                f"HTTP {response.status_code}: {response.text[:300]}",
            )
            raise LlmHttpError(
                response.status_code,
                response.text[:300],
                response.headers.get("Retry-After"),
            )
        return self._parse_response(
            response, provider.model, stage, incident_id, started
        )

    def _parse_response(
        self,
        response: httpx.Response,
        model: str,
        stage: str,
        incident_id: Optional[UUID],
        started: float,
    ) -> LlmResult:
        latency_ms = int((time.monotonic() - started) * 1000)
        try:
            body = response.json()
            text = body["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise ValueError("LLM returned non-string content")
            usage = body.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            completion_tokens = int(usage.get("completion_tokens") or 0)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            self._log_failure(
                stage,
                incident_id,
                model,
                started,
                f"unexpected response shape: {exc}",
            )
            raise LlmUnavailableError(f"unexpected response shape: {exc}") from exc

        self._write_log(
            stage=stage,
            incident_id=incident_id,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            success=True,
            error_message=None,
        )
        logger.info(
            "llm.call_succeeded",
            stage=stage,
            model=model,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        return LlmResult(
            text=text,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
        )

    def _log_failure(
        self,
        stage: str,
        incident_id: Optional[UUID],
        model: str,
        started: float,
        error_message: str,
    ) -> None:
        """Logs a failed attempt; never logs the API key or request body."""
        latency_ms = int((time.monotonic() - started) * 1000)
        self._write_log(
            stage=stage,
            incident_id=incident_id,
            model=model,
            prompt_tokens=0,
            completion_tokens=0,
            latency_ms=latency_ms,
            success=False,
            error_message=error_message[:500],
        )
        logger.warn(
            "llm.call_failed",
            stage=stage,
            model=model,
            latency_ms=latency_ms,
            error=error_message[:200],
        )

    def _write_log(self, **fields: Any) -> None:
        """Writes the llm_call_log row; a logging failure is not fatal.

        Tech debt OBS-004: if the log insert itself fails (DB down),
        raising here would turn a possibly successful diagnosis into a
        failed one. The failure is logged instead of swallowed (R-41).
        """
        try:
            self._logs.create(**fields)
        except Exception as exc:  # noqa: BLE001 — logging must not mask the call
            logger.error(
                "llm.log_write_failed",
                stage=fields.get("stage"),
                model=fields.get("model"),
                error=str(exc),
            )
        # Phase 9: single choke point for every attempt, success or failure.
        record_llm_call(
            str(fields.get("stage") or "unknown"),
            bool(fields.get("success")),
            max(0.0, float(fields.get("latency_ms") or 0)) / 1000.0,
        )
