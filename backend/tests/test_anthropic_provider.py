"""The real provider, exercised against a fake SDK client (no network in CI)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest

from app.core.config import Settings
from app.core.errors import (
    ConfigurationError,
    ProviderAuthError,
    ProviderRefusalError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.extraction.providers.anthropic_provider import SERVER_FALLBACK_BETA, AnthropicProvider
from app.services.extraction.providers.base import ImageInput, ProviderRequest
from app.services.extraction.schema import LLM_OUTPUT_JSON_SCHEMA
from tests.conftest import load_expected


def response(payload: dict[str, Any] | None = None, *, stop_reason: str = "end_turn", model: str = "claude-opus-5-5"):
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=json.dumps(payload or {})),
        ],
        stop_reason=stop_reason,
        model=model,
        usage=SimpleNamespace(
            input_tokens=3000, output_tokens=1000, cache_creation_input_tokens=0, cache_read_input_tokens=0
        ),
        _request_id="req_test",
    )


class FakeMessages:
    def __init__(self, result: Any):
        self.result = result
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeClient:
    def __init__(self, result: Any):
        self.messages = FakeMessages(result)
        self.beta = SimpleNamespace(messages=FakeMessages(result))


def make_request() -> ProviderRequest:
    return ProviderRequest(
        system_prompt="SYSTEM",
        user_text="USER",
        images=[ImageInput("image/png", b"\x89PNG fake", 1), ImageInput("image/png", b"\x89PNG fake2", 2)],
        output_schema=LLM_OUTPUT_JSON_SCHEMA,
        document_sha256="0" * 64,
        filename="a.pdf",
    )


def settings(**overrides: Any) -> Settings:
    return Settings(app_mode="live", llm_provider="anthropic", anthropic_api_key="sk-test", **overrides)


def test_request_shape_uses_structured_outputs_images_and_fallback() -> None:
    client = FakeClient(response(load_expected("inv_sharon_2026_09")))
    provider = AnthropicProvider(settings(), client=client)
    result = provider.extract(make_request())
    call = client.beta.messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["betas"] == [SERVER_FALLBACK_BETA] and call["fallbacks"] == "default"
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": LLM_OUTPUT_JSON_SCHEMA}
    assert call["output_config"]["effort"] == "medium"
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    content = call["messages"][0]["content"]
    assert [b["type"] for b in content] == ["text", "image", "text", "image", "text"]
    assert content[1]["source"]["media_type"] == "image/png"
    assert "thinking" not in call  # Opus 5.5 is always adaptive; no budget_tokens
    assert result.payload["document_number"] == "2026-0912"
    assert result.usage.input_tokens == 3000 and not result.simulated
    # 3000 x $4/M + 1000 x $20/M = 0.032
    assert result.estimated_cost_usd == Decimal("0.032000")
    assert result.request_id == "req_test"


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        # 1000 x $4 + 500 x $20 + 2000 cache-read x $4 x 0.05 + 400 cache-write x $4 x 1.25 = $0.0164
        ("claude-opus-5-5", Decimal("0.016400")),
        # Sonnet 5.5 cache reads are also 0.05x: 1000 x $2 + 500 x $10 + 2000 x $0.10 + 400 x $2.50 = $0.0082
        ("claude-sonnet-5-5", Decimal("0.008200")),
        # Older models keep 0.1x: 1000 x $3 + 500 x $15 + 2000 x $0.30 + 400 x $3.75 = $0.0126
        ("claude-sonnet-4-6", Decimal("0.012600")),
    ],
)
def test_cost_estimate_uses_model_specific_cache_prices(model: str, expected: Decimal) -> None:
    raw = response({}, model=model)
    raw.usage = SimpleNamespace(
        input_tokens=1000, output_tokens=500, cache_creation_input_tokens=400, cache_read_input_tokens=2000
    )
    result = AnthropicProvider(settings(llm_model=model), client=FakeClient(raw)).extract(make_request())
    assert result.estimated_cost_usd == expected


def test_no_fallback_for_models_without_it_and_unknown_price() -> None:
    client = FakeClient(response({}, model="claude-custom"))
    provider = AnthropicProvider(settings(llm_model="claude-custom"), client=client)
    result = provider.extract(make_request())
    assert client.messages.calls and not client.beta.messages.calls
    assert result.estimated_cost_usd is None  # never guess a price


@pytest.mark.parametrize(
    ("stop_reason", "error"),
    [("refusal", ProviderRefusalError), ("max_tokens", ProviderResponseError)],
)
def test_stop_reasons(stop_reason: str, error: type[Exception]) -> None:
    provider = AnthropicProvider(settings(), client=FakeClient(response({}, stop_reason=stop_reason)))
    with pytest.raises(error):
        provider.extract(make_request())


def test_invalid_json_is_reported() -> None:
    bad = response({})
    bad.content = [SimpleNamespace(type="text", text="not json")]
    with pytest.raises(ProviderResponseError):
        AnthropicProvider(settings(), client=FakeClient(bad)).extract(make_request())


def _status_error(cls: type[anthropic.APIStatusError], status: int) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom", response=httpx2.Response(status, request=request), body=None)


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        (lambda: anthropic.APITimeoutError(request=httpx2.Request("POST", "https://x")), ProviderTimeoutError),
        (lambda: anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x")), ProviderUnavailableError),
        (lambda: _status_error(anthropic.AuthenticationError, 401), ProviderAuthError),
        (lambda: _status_error(anthropic.RateLimitError, 429), ProviderUnavailableError),
        (lambda: _status_error(anthropic.InternalServerError, 500), ProviderUnavailableError),
        (lambda: _status_error(anthropic.BadRequestError, 400), ProviderResponseError),
    ],
)
def test_sdk_errors_are_mapped(exception: Any, expected: type[Exception]) -> None:
    provider = AnthropicProvider(settings(), client=FakeClient(exception()))
    with pytest.raises(expected):
        provider.extract(make_request())


def test_missing_api_key_is_a_configuration_error() -> None:
    with pytest.raises(ConfigurationError):
        AnthropicProvider(Settings(app_mode="live", anthropic_api_key=None))


def test_live_mode_without_key_degrades_health_and_never_falls_back(make_client: Any) -> None:
    from tests.conftest import ingest

    client = make_client(app_mode="live", llm_provider="anthropic", anthropic_api_key=None)
    health = client.get("/api/health").json()
    assert health["status"] == "degraded" and health["mode"] == "live" and not health["live_ready"]
    email = ingest(client, "e01_sharon_sep.eml")
    doc = client.get(f"/api/documents/{email['attachments'][0]['document_id']}").json()
    assert doc["status"] == "FAILED" and doc["error_code"] == "missing_api_key"
    assert client.get("/api/excel/info").json()["documents"] == 0
