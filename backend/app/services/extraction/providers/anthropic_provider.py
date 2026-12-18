"""Anthropic Claude provider: multimodal (page images + text layer) extraction with structured outputs."""

from __future__ import annotations

import base64
import json
import logging
import time
from decimal import Decimal
from typing import Any

import anthropic

from app.core.config import (
    CACHE_READ_PRICE_MULTIPLIER,
    CACHE_WRITE_PRICE_MULTIPLIER,
    DEFAULT_CACHE_READ_PRICE_MULTIPLIER,
    MODELS_WITH_SERVER_FALLBACK,
    Settings,
)
from app.core.errors import (
    ConfigurationError,
    ProviderAuthError,
    ProviderRefusalError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.extraction.providers.base import ProviderRequest, ProviderResponse, ProviderUsage

logger = logging.getLogger(__name__)

SERVER_FALLBACK_BETA = "server-side-fallback-2026-07-01"
MTOK = Decimal(1_000_000)


class AnthropicProvider:
    name = "anthropic"
    simulated = False

    def __init__(self, settings: Settings, client: Any | None = None):
        self.settings = settings
        self.model = settings.llm_model
        if client is None:
            if settings.anthropic_api_key is None:
                raise ConfigurationError(
                    "LIVE mode requires ANTHROPIC_API_KEY. Set it in .env or switch APP_MODE=demo.",
                    code="missing_api_key",
                )
            client = anthropic.Anthropic(
                api_key=settings.anthropic_api_key.get_secret_value(),
                timeout=settings.llm_timeout_seconds,
                max_retries=settings.llm_max_retries,  # SDK retries 408/409/429/5xx + connection errors
            )
        self._client = client

    def describe(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "model": self.model,
            "effort": self.settings.llm_effort,
            "simulated": False,
            "refusal_fallback": self._use_fallback(),
        }

    def _use_fallback(self) -> bool:
        return self.settings.llm_refusal_fallback and self.model in MODELS_WITH_SERVER_FALLBACK

    def _build_kwargs(self, request: ProviderRequest) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        for image in request.images:
            content.append({"type": "text", "text": f"Page {image.page_number}:"})
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": image.media_type,
                        "data": base64.standard_b64encode(image.data).decode("ascii"),
                    },
                }
            )
        content.append({"type": "text", "text": request.user_text})
        return {
            "model": self.model,
            "max_tokens": self.settings.llm_max_tokens,
            "system": [{"type": "text", "text": request.system_prompt, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "output_config": {
                "effort": self.settings.llm_effort,
                "format": {"type": "json_schema", "schema": request.output_schema},
            },
        }

    def extract(self, request: ProviderRequest) -> ProviderResponse:
        kwargs = self._build_kwargs(request)
        started = time.perf_counter()
        try:
            if self._use_fallback():
                response = self._client.beta.messages.create(
                    betas=[SERVER_FALLBACK_BETA], fallbacks="default", **kwargs
                )
            else:
                response = self._client.messages.create(**kwargs)
        except anthropic.APITimeoutError as exc:
            raise ProviderTimeoutError(
                f"The AI provider did not answer within {self.settings.llm_timeout_seconds:.0f}s "
                f"(after {self.settings.llm_max_retries} retries). Try again or raise LLM_TIMEOUT_SECONDS."
            ) from exc
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise ProviderAuthError("The AI provider rejected the API key. Check ANTHROPIC_API_KEY.") from exc
        except anthropic.NotFoundError as exc:
            raise ProviderAuthError(f"Model '{self.model}' was not found. Check LLM_MODEL.") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderUnavailableError("The AI provider is rate limiting requests. Retry in a minute.") from exc
        except anthropic.BadRequestError as exc:
            raise ProviderResponseError(f"The AI provider rejected the request: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderUnavailableError(f"The AI provider returned HTTP {exc.status_code}. Retry later.") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailableError("Could not reach the AI provider (network error).") from exc
        duration_ms = int((time.perf_counter() - started) * 1000)

        stop_reason = getattr(response, "stop_reason", None)
        if stop_reason == "refusal":
            raise ProviderRefusalError("The AI model declined to process this document.")
        if stop_reason == "max_tokens":
            raise ProviderResponseError(
                "The AI response was truncated (max_tokens reached). Raise LLM_MAX_TOKENS or reduce pages."
            )

        text = next((block.text for block in response.content if getattr(block, "type", None) == "text"), None)
        if not text:
            raise ProviderResponseError("The AI response contained no structured output.")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProviderResponseError("The AI response was not valid JSON.") from exc
        if not isinstance(payload, dict):
            raise ProviderResponseError("The AI response was not a JSON object.")

        served_model = getattr(response, "model", None) or self.model
        usage = self._usage(getattr(response, "usage", None))
        notes = []
        if served_model != self.model:
            notes.append(f"Served by fallback model {served_model} after a refusal by {self.model}.")
        return ProviderResponse(
            payload=payload,
            provider=self.name,
            model=served_model,
            simulated=False,
            duration_ms=duration_ms,
            usage=usage,
            estimated_cost_usd=self._estimate_cost(served_model, usage),
            request_id=getattr(response, "_request_id", None),
            notes=notes,
        )

    @staticmethod
    def _usage(raw: Any) -> ProviderUsage:
        if raw is None:
            return ProviderUsage()
        return ProviderUsage(
            input_tokens=getattr(raw, "input_tokens", None),
            output_tokens=getattr(raw, "output_tokens", None),
            cache_creation_input_tokens=getattr(raw, "cache_creation_input_tokens", None),
            cache_read_input_tokens=getattr(raw, "cache_read_input_tokens", None),
        )

    def _estimate_cost(self, model: str, usage: ProviderUsage) -> Decimal | None:
        """Token usage x public list price. Returns None when the price or usage is unknown."""
        prices = self.settings.model_prices(model)
        if prices is None or usage.input_tokens is None or usage.output_tokens is None:
            return None
        price_in, price_out = prices
        cache_read = CACHE_READ_PRICE_MULTIPLIER.get(model, DEFAULT_CACHE_READ_PRICE_MULTIPLIER)
        cost = (
            Decimal(usage.input_tokens) * price_in
            + Decimal(usage.output_tokens) * price_out
            + Decimal(usage.cache_creation_input_tokens or 0) * price_in * CACHE_WRITE_PRICE_MULTIPLIER
            + Decimal(usage.cache_read_input_tokens or 0) * price_in * cache_read
        ) / MTOK
        return cost.quantize(Decimal("0.000001"))
