"""Google Gemini provider: page images + text layer with native JSON-schema structured output.

Free-tier friendly: requests are spaced client-side (GEMINI_REQUESTS_PER_MINUTE), transient failures
are retried a bounded number of times (LLM_MAX_RETRIES), a 429 is retried only when the server asks
for a short wait, and an exhausted daily quota fails immediately. There is never a fallback to another
model, another provider or DEMO responses.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.config import CACHE_READ_PRICE_MULTIPLIER, DEFAULT_CACHE_READ_PRICE_MULTIPLIER, Settings
from app.core.errors import (
    ConfigurationError,
    ExtractionError,
    ProviderAuthError,
    ProviderQuotaError,
    ProviderRateLimitError,
    ProviderRefusalError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.extraction.providers.base import ProviderRequest, ProviderResponse, ProviderUsage

logger = logging.getLogger(__name__)

MTOK = Decimal(1_000_000)
THINKING_LEVELS = {
    "low": types.ThinkingLevel.LOW,
    "medium": types.ThinkingLevel.MEDIUM,
    "high": types.ThinkingLevel.HIGH,
    "xhigh": types.ThinkingLevel.HIGH,  # Flash-Lite tops out at high
    "max": types.ThinkingLevel.HIGH,
}
MEDIA_RESOLUTIONS = {
    "low": types.MediaResolution.MEDIA_RESOLUTION_LOW,
    "medium": types.MediaResolution.MEDIA_RESOLUTION_MEDIUM,
    "high": types.MediaResolution.MEDIA_RESOLUTION_HIGH,
}
REFUSAL_FINISH_REASONS = {
    "SAFETY",
    "RECITATION",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "IMAGE_SAFETY",
    "IMAGE_PROHIBITED_CONTENT",
    "MODEL_ARMOR",
}
RETRYABLE_STATUS = {500, 502, 503, 504}


def _transient_network_errors() -> tuple[type[BaseException], ...]:
    found: list[type[BaseException]] = []
    for module_name in ("httpx", "httpx2"):
        try:
            module = __import__(module_name)
        except ImportError:
            continue
        found.extend([module.TimeoutException, module.TransportError])
    return tuple(found)


NETWORK_ERRORS = _transient_network_errors()


class RequestRateLimiter:
    """Spaces request start times so that at most ``per_minute`` requests start per minute.

    One instance is shared by every thread that uses the provider (production worker, Playground,
    regression runs), so concurrent callers queue for distinct slots instead of bursting.
    """

    def __init__(self, per_minute: int, *, clock: Callable[[], float], sleep: Callable[[float], None]):
        self.interval = 60.0 / per_minute if per_minute > 0 else 0.0
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_start = 0.0

    def acquire(self) -> float:
        if not self.interval:
            return 0.0
        with self._lock:
            now = self._clock()
            start = max(now, self._next_start)
            self._next_start = start + self.interval
        wait = start - now
        if wait > 0:
            self._sleep(wait)
        return wait


def _error_info(exc: genai_errors.APIError) -> tuple[list[str], str | None, float | None]:
    """(quota ids, ErrorInfo reason, server-requested retry delay in seconds) from a Google API error."""
    body = exc.details if isinstance(exc.details, dict) else {}
    details = body.get("error", {}).get("details", []) if isinstance(body.get("error"), dict) else []
    quota_ids: list[str] = []
    reason: str | None = None
    retry_delay: float | None = None
    for item in details if isinstance(details, list) else []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("@type", ""))
        if kind.endswith("QuotaFailure"):
            quota_ids += [str(v.get("quotaId", "")) for v in item.get("violations", []) if isinstance(v, dict)]
        elif kind.endswith("ErrorInfo"):
            reason = item.get("reason")
        elif kind.endswith("RetryInfo"):
            match = re.fullmatch(r"\s*([\d.]+)s\s*", str(item.get("retryDelay", "")))
            if match:
                retry_delay = float(match.group(1))
    return quota_ids, reason, retry_delay


@dataclass
class _Failure:
    error: ExtractionError
    retry: bool
    delay: float | None = None  # wait requested by the server (RetryInfo), if any


class GeminiProvider:
    name = "gemini"
    simulated = False

    def __init__(
        self,
        settings: Settings,
        client: Any | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.settings = settings
        self.model = settings.llm_model
        if client is None:
            if settings.gemini_api_key is None:
                raise ConfigurationError(
                    "LIVE mode with LLM_PROVIDER=gemini requires your own GEMINI_API_KEY "
                    "(Google AI Studio). Set it in .env or switch APP_MODE=demo.",
                    code="missing_api_key",
                )
            client = genai.Client(
                api_key=settings.gemini_api_key.get_secret_value(),
                # Milliseconds. Retries are handled below (the SDK default is no retry).
                http_options=types.HttpOptions(timeout=int(settings.llm_timeout_seconds * 1000)),
            )
        self._client = client
        self._sleep = sleep
        self._limiter = RequestRateLimiter(settings.gemini_requests_per_minute, clock=clock, sleep=sleep)

    def describe(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "model": self.model,
            "effort": self.settings.llm_effort,
            "simulated": False,
            "media_resolution": self.settings.gemini_media_resolution,
            "requests_per_minute": self.settings.gemini_requests_per_minute or None,
        }

    # --- Request -------------------------------------------------------------------------

    def _media_resolution(self, request: ProviderRequest) -> types.MediaResolution:
        setting = self.settings.gemini_media_resolution
        if setting == "auto":
            # Scans and photos are read from pixels only; with a reliable text layer the exact
            # characters come from the text, and the image mainly carries the layout.
            setting = "medium" if request.has_text_layer else "high"
        return MEDIA_RESOLUTIONS[setting]

    def _build_call(self, request: ProviderRequest) -> dict[str, Any]:
        parts: list[types.Part] = []
        for image in request.images:
            parts.append(types.Part.from_text(text=f"Page {image.page_number}:"))
            parts.append(types.Part.from_bytes(data=image.data, mime_type=image.media_type))
        parts.append(types.Part.from_text(text=request.user_text))
        config = types.GenerateContentConfig(
            system_instruction=request.system_prompt,
            response_mime_type="application/json",
            response_json_schema=request.output_schema,
            max_output_tokens=self.settings.llm_max_tokens,
            thinking_config=types.ThinkingConfig(thinking_level=THINKING_LEVELS[self.settings.llm_effort]),
            media_resolution=self._media_resolution(request),
        )
        return {"model": self.model, "contents": [types.Content(role="user", parts=parts)], "config": config}

    # --- Errors --------------------------------------------------------------------------

    def _classify(self, exc: genai_errors.APIError) -> _Failure:
        quota_ids, reason, retry_delay = _error_info(exc)
        code = exc.code or 0
        message = str(exc.message or exc.status or "")
        if code == 429:
            if any("PerDay" in q for q in quota_ids):
                return _Failure(
                    ProviderQuotaError(
                        f"The daily Gemini quota for {self.model} is used up (free-tier quotas reset at "
                        "midnight Pacific time). Try again later or use a key from a billed project. "
                        "The system does not switch to another model or provider."
                    ),
                    retry=False,
                )
            too_long = retry_delay is not None and retry_delay > self.settings.gemini_max_retry_wait_seconds
            return _Failure(
                ProviderRateLimitError(
                    "Gemini is rate limiting requests (per-minute limit of the project). Retry in a minute "
                    "or lower GEMINI_REQUESTS_PER_MINUTE."
                ),
                retry=not too_long,
                delay=retry_delay,
            )
        if reason == "API_KEY_INVALID" or "API key not valid" in message or code in (401, 403):
            return _Failure(
                ProviderAuthError("Gemini rejected the API key or its permissions. Check GEMINI_API_KEY."),
                retry=False,
            )
        if code == 404:
            return _Failure(
                ProviderAuthError(f"Gemini model '{self.model}' was not found or is not available. Check LLM_MODEL."),
                retry=False,
            )
        if code in RETRYABLE_STATUS:
            return _Failure(
                ProviderUnavailableError(f"Gemini returned HTTP {code} ({exc.status}). Retry later."), retry=True
            )
        return _Failure(ProviderResponseError(f"Gemini rejected the request (HTTP {code}): {message[:300]}"), False)

    def _backoff(self, attempt: int, requested: float | None) -> float:
        if requested is not None:
            return requested
        return min(self.settings.gemini_max_retry_wait_seconds, 4.0 * 2**attempt)

    # --- Call ----------------------------------------------------------------------------

    def extract(self, request: ProviderRequest) -> ProviderResponse:
        call = self._build_call(request)
        attempts = 1 + self.settings.llm_max_retries
        notes: list[str] = []
        started = time.perf_counter()
        queued = 0.0
        response = None
        for attempt in range(attempts):
            before = time.perf_counter()
            waited = self._limiter.acquire()
            queued += time.perf_counter() - before
            if waited >= 1:
                notes.append(f"Waited {waited:.0f}s for the Gemini request-rate limit.")
            try:
                response = self._client.models.generate_content(**call)
                break
            except genai_errors.APIError as exc:
                failure = self._classify(exc)
                logger.warning("Gemini request failed: HTTP %s %s", exc.code, exc.status)
                if not failure.retry or attempt == attempts - 1:
                    raise failure.error from exc
                delay = self._backoff(attempt, failure.delay)
                notes.append(f"Retried after HTTP {exc.code} ({exc.status}); waited {delay:.0f}s.")
                self._sleep(delay)
            except NETWORK_ERRORS as exc:
                is_timeout = "Timeout" in type(exc).__name__
                logger.warning("Gemini request failed: %s", type(exc).__name__)
                if attempt == attempts - 1:
                    if is_timeout:
                        raise ProviderTimeoutError(
                            f"Gemini did not answer within {self.settings.llm_timeout_seconds:.0f}s "
                            f"({attempts} attempts). Try again or raise LLM_TIMEOUT_SECONDS."
                        ) from exc
                    raise ProviderUnavailableError("Could not reach the Gemini API (network error).") from exc
                delay = self._backoff(attempt, None)
                notes.append(f"Retried after {type(exc).__name__}; waited {delay:.0f}s.")
                self._sleep(delay)
        # Client-side rate-limit queueing is not model latency (it is reported in the notes instead).
        duration_ms = int((time.perf_counter() - started - queued) * 1000)
        assert response is not None
        return self._to_response(response, duration_ms, notes)

    def _to_response(self, response: Any, duration_ms: int, notes: list[str]) -> ProviderResponse:
        feedback = getattr(response, "prompt_feedback", None)
        block_reason = getattr(feedback, "block_reason", None) if feedback else None
        if block_reason:
            raise ProviderRefusalError(f"Gemini blocked the request ({_enum_name(block_reason)}).")
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            raise ProviderResponseError("The Gemini response contained no candidate.")
        candidate = candidates[0]
        finish = _enum_name(getattr(candidate, "finish_reason", None))
        if finish in REFUSAL_FINISH_REASONS:
            raise ProviderRefusalError(f"Gemini declined to process this document ({finish}).")
        if finish == "MAX_TOKENS":
            raise ProviderResponseError(
                "The AI response was truncated (max output tokens reached). Raise LLM_MAX_TOKENS or reduce pages."
            )
        if finish not in (None, "STOP", "FINISH_REASON_UNSPECIFIED"):
            raise ProviderResponseError(f"Gemini stopped without a complete answer ({finish}).")

        content = getattr(candidate, "content", None)
        texts = [
            p.text
            for p in (getattr(content, "parts", None) or [])
            if getattr(p, "text", None) and not getattr(p, "thought", False)
        ]
        if not texts:
            raise ProviderResponseError("The Gemini response contained no structured output.")
        try:
            payload = json.loads("".join(texts))
        except json.JSONDecodeError as exc:
            raise ProviderResponseError("The Gemini response was not valid JSON.") from exc
        if not isinstance(payload, dict):
            raise ProviderResponseError("The Gemini response was not a JSON object.")

        usage, thinking = self._usage(getattr(response, "usage_metadata", None))
        if thinking:
            notes.append(f"Thinking tokens: {thinking} (billed as output).")
        served_model = getattr(response, "model_version", None) or self.model
        cost = self._estimate_cost(served_model, usage)
        if cost is not None:
            notes.append("Cost estimated at the paid-tier list price; free-tier requests are not billed.")
        return ProviderResponse(
            payload=payload,
            provider=self.name,
            model=served_model,
            simulated=False,
            duration_ms=duration_ms,
            usage=usage,
            estimated_cost_usd=cost,
            request_id=getattr(response, "response_id", None),
            notes=notes,
        )

    @staticmethod
    def _usage(raw: Any) -> tuple[ProviderUsage, int]:
        """Gemini reports the prompt total (cached tokens included) and thinking separately from the answer."""
        if raw is None:
            return ProviderUsage(), 0
        prompt = getattr(raw, "prompt_token_count", None)
        answer = getattr(raw, "candidates_token_count", None) or 0
        thinking = getattr(raw, "thoughts_token_count", None) or 0
        cached = getattr(raw, "cached_content_token_count", None) or 0
        return (
            ProviderUsage(
                input_tokens=prompt,
                output_tokens=(answer + thinking) if prompt is not None else None,
                cache_read_input_tokens=cached or None,
            ),
            thinking,
        )

    def _estimate_cost(self, model: str, usage: ProviderUsage) -> Decimal | None:
        """Tokens x paid-tier list price (input includes cached tokens, billed at the cache rate)."""
        prices = self.settings.model_prices(model)
        if prices is None or usage.input_tokens is None or usage.output_tokens is None:
            return None
        price_in, price_out = prices
        cached = usage.cache_read_input_tokens or 0
        cache_rate = CACHE_READ_PRICE_MULTIPLIER.get(model, DEFAULT_CACHE_READ_PRICE_MULTIPLIER)
        cost = (
            Decimal(usage.input_tokens - cached) * price_in
            + Decimal(cached) * price_in * cache_rate
            + Decimal(usage.output_tokens) * price_out
        ) / MTOK
        return cost.quantize(Decimal("0.000001"))


def _enum_name(value: Any) -> str | None:
    if value is None:
        return None
    return str(getattr(value, "name", value))
