"""The Gemini provider, exercised against a fake google-genai client (no network in CI)."""

from __future__ import annotations

import json
import logging
import time
from decimal import Decimal
from typing import Any

import httpx
import pytest
from google.genai import errors as genai_errors
from google.genai import types

from app.core.config import Settings
from app.core.errors import (
    ConfigurationError,
    ProviderAuthError,
    ProviderQuotaError,
    ProviderRateLimitError,
    ProviderRefusalError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.extraction.providers.base import ImageInput, ProviderRequest
from app.services.extraction.providers.gemini_provider import GeminiProvider, RequestRateLimiter
from app.services.extraction.schema import LLM_OUTPUT_JSON_SCHEMA
from tests.conftest import load_expected

MODEL = "gemini-3.1-flash-lite"


def response(
    payload: dict[str, Any] | None = None,
    *,
    text: str | None = None,
    finish: types.FinishReason = types.FinishReason.STOP,
    blocked: types.BlockedReason | None = None,
    thought_only: bool = False,
) -> types.GenerateContentResponse:
    parts = [types.Part(text="reasoning", thought=True)]
    if not thought_only:
        parts.append(types.Part(text=text if text is not None else json.dumps(payload or {})))
    return types.GenerateContentResponse(
        candidates=[] if blocked else [types.Candidate(content=types.Content(parts=parts), finish_reason=finish)],
        prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason=blocked) if blocked else None,
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=3000,
            candidates_token_count=800,
            thoughts_token_count=200,
            cached_content_token_count=1000,
        ),
        model_version=MODEL,
        response_id="resp_1",
    )


def api_error(code: int, status: str, message: str = "error", *details: dict[str, Any]) -> genai_errors.APIError:
    body = {"error": {"code": code, "message": message, "status": status, "details": list(details)}}
    return (genai_errors.ClientError if code < 500 else genai_errors.ServerError)(code, body)


def quota(quota_id: str) -> dict[str, Any]:
    return {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]}


def retry_info(delay: str) -> dict[str, Any]:
    return {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}


class FakeModels:
    def __init__(self, results: list[Any]):
        self.results = results
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, BaseException):
            raise result
        return result


class FakeClient:
    def __init__(self, *results: Any):
        self.models = FakeModels(list(results))


def settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "app_mode": "live",
        "llm_provider": "gemini",
        "gemini_api_key": "test-key-not-real",
        "gemini_requests_per_minute": 0,  # the limiter is tested on its own
    }
    return Settings(**{**base, **overrides})


def provider(*results: Any, sleeps: list[float] | None = None, **overrides: Any) -> GeminiProvider:
    record = sleeps if sleeps is not None else []
    return GeminiProvider(settings(**overrides), client=FakeClient(*results), sleep=record.append, clock=lambda: 0.0)


def make_request(*, has_text_layer: bool = False) -> ProviderRequest:
    return ProviderRequest(
        system_prompt="SYSTEM",
        user_text="USER",
        images=[ImageInput("image/jpeg", b"\xff\xd8 page-1", 1), ImageInput("image/jpeg", b"\xff\xd8 page-2", 2)],
        output_schema=LLM_OUTPUT_JSON_SCHEMA,
        document_sha256="0" * 64,
        filename="a.pdf",
        has_text_layer=has_text_layer,
    )


def test_request_uses_native_json_schema_page_images_and_thinking() -> None:
    gemini = provider(response(load_expected("inv_sharon_2026_09")))
    result = gemini.extract(make_request())
    call = gemini._client.models.calls[0]
    assert call["model"] == MODEL
    config: types.GenerateContentConfig = call["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == LLM_OUTPUT_JSON_SCHEMA
    assert config.system_instruction == "SYSTEM"
    assert config.thinking_config.thinking_level == types.ThinkingLevel.MEDIUM  # LLM_EFFORT=medium
    assert config.media_resolution == types.MediaResolution.MEDIA_RESOLUTION_HIGH  # scan / photo
    assert config.max_output_tokens == 16000
    parts = call["contents"][0].parts
    assert [p.text or p.inline_data.mime_type for p in parts] == [
        "Page 1:",
        "image/jpeg",
        "Page 2:",
        "image/jpeg",
        "USER",
    ]
    assert parts[1].inline_data.data == b"\xff\xd8 page-1"
    # Structured answer parsed, reasoning part ignored.
    assert result.payload["document_number"] == "2026-0912" and not result.simulated
    assert (result.provider, result.model, result.request_id) == ("gemini", MODEL, "resp_1")
    # Usage: prompt total incl. 1000 cached tokens; output = answer 800 + thinking 200.
    assert result.usage.input_tokens == 3000 and result.usage.output_tokens == 1000
    assert result.usage.cache_read_input_tokens == 1000
    # (2000 x $0.25 + 1000 x $0.025 + 1000 x $1.50) / 1M = $0.002025
    assert result.estimated_cost_usd == Decimal("0.002025")
    assert any("Thinking tokens: 200" in n for n in result.notes)
    assert any("free-tier requests are not billed" in n for n in result.notes)


@pytest.mark.parametrize(
    ("has_text_layer", "setting", "expected"),
    [
        (True, "auto", types.MediaResolution.MEDIA_RESOLUTION_MEDIUM),
        (False, "auto", types.MediaResolution.MEDIA_RESOLUTION_HIGH),
        (False, "low", types.MediaResolution.MEDIA_RESOLUTION_LOW),
        (True, "high", types.MediaResolution.MEDIA_RESOLUTION_HIGH),
    ],
)
def test_media_resolution_policy(has_text_layer: bool, setting: str, expected: types.MediaResolution) -> None:
    gemini = provider(response({}), gemini_media_resolution=setting)
    gemini.extract(make_request(has_text_layer=has_text_layer))
    assert gemini._client.models.calls[0]["config"].media_resolution == expected


def test_effort_maps_to_thinking_level() -> None:
    gemini = provider(response({}), llm_effort="low")
    gemini.extract(make_request())
    assert gemini._client.models.calls[0]["config"].thinking_config.thinking_level == types.ThinkingLevel.LOW


def test_per_minute_429_waits_the_server_delay_then_succeeds() -> None:
    sleeps: list[float] = []
    limited = api_error(
        429,
        "RESOURCE_EXHAUSTED",
        "quota",
        quota("GenerateRequestsPerMinutePerProjectPerModel-FreeTier"),
        retry_info("7s"),
    )
    gemini = provider(limited, response({}), sleeps=sleeps)
    result = gemini.extract(make_request())
    assert sleeps == [7.0] and len(gemini._client.models.calls) == 2
    assert any("Retried after HTTP 429" in n for n in result.notes)


def test_daily_quota_exhaustion_fails_immediately() -> None:
    sleeps: list[float] = []
    exhausted = api_error(
        429,
        "RESOURCE_EXHAUSTED",
        "quota",
        quota("GenerateRequestsPerDayPerProjectPerModel-FreeTier"),
        retry_info("30s"),
    )
    gemini = provider(exhausted, sleeps=sleeps)
    with pytest.raises(ProviderQuotaError) as info:
        gemini.extract(make_request())
    assert info.value.code == "ai_quota_exhausted" and "does not switch" in info.value.message
    assert len(gemini._client.models.calls) == 1 and sleeps == []


def test_rate_limit_retries_are_bounded_and_use_one_model() -> None:
    sleeps: list[float] = []
    gemini = provider(api_error(429, "RESOURCE_EXHAUSTED"), sleeps=sleeps, llm_max_retries=2)
    with pytest.raises(ProviderRateLimitError) as info:
        gemini.extract(make_request())
    assert info.value.code == "ai_rate_limited"
    assert len(gemini._client.models.calls) == 3 and sleeps == [4.0, 8.0]
    assert {c["model"] for c in gemini._client.models.calls} == {MODEL}  # never another model


def test_server_delay_longer_than_allowed_is_not_waited() -> None:
    sleeps: list[float] = []
    gemini = provider(api_error(429, "RESOURCE_EXHAUSTED", "q", retry_info("120s")), sleeps=sleeps)
    with pytest.raises(ProviderRateLimitError):
        gemini.extract(make_request())
    assert len(gemini._client.models.calls) == 1 and sleeps == []


def test_server_errors_are_retried_with_backoff() -> None:
    sleeps: list[float] = []
    gemini = provider(api_error(503, "UNAVAILABLE"), response({}), sleeps=sleeps)
    gemini.extract(make_request())
    assert sleeps == [4.0] and len(gemini._client.models.calls) == 2


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            api_error(
                400,
                "INVALID_ARGUMENT",
                "API key not valid. Please pass a valid API key.",
                {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"},
            ),
            ProviderAuthError,
        ),
        (api_error(403, "PERMISSION_DENIED"), ProviderAuthError),
        (api_error(404, "NOT_FOUND", "models/x is not found"), ProviderAuthError),
        (api_error(400, "INVALID_ARGUMENT", "Request payload size exceeds the limit"), ProviderResponseError),
    ],
)
def test_non_retryable_errors(error: Exception, expected: type[Exception]) -> None:
    sleeps: list[float] = []
    gemini = provider(error, sleeps=sleeps)
    with pytest.raises(expected):
        gemini.extract(make_request())
    assert len(gemini._client.models.calls) == 1 and sleeps == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [(httpx.ReadTimeout("timed out"), ProviderTimeoutError), (httpx.ConnectError("refused"), ProviderUnavailableError)],
)
def test_network_failures_are_retried_then_reported(error: Exception, expected: type[Exception]) -> None:
    gemini = provider(error, llm_max_retries=1)
    with pytest.raises(expected):
        gemini.extract(make_request())
    assert len(gemini._client.models.calls) == 2


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (response(blocked=types.BlockedReason.SAFETY), ProviderRefusalError),
        (response({}, finish=types.FinishReason.SAFETY), ProviderRefusalError),
        (response({}, finish=types.FinishReason.MAX_TOKENS), ProviderResponseError),
        (response(text="this is not json"), ProviderResponseError),
        (response(text="[1, 2]"), ProviderResponseError),
        (response(thought_only=True), ProviderResponseError),
    ],
)
def test_unusable_answers_fail_without_fabricating(result: Any, expected: type[Exception]) -> None:
    with pytest.raises(expected):
        provider(result).extract(make_request())


def test_rate_limiter_spaces_concurrent_requests() -> None:
    sleeps: list[float] = []
    limiter = RequestRateLimiter(30, clock=lambda: 100.0, sleep=sleeps.append)  # one start every 2 s
    assert [limiter.acquire() for _ in range(3)] == [0.0, 2.0, 4.0]
    assert sleeps == [2.0, 4.0]
    unlimited = RequestRateLimiter(0, clock=lambda: 0.0, sleep=sleeps.append)
    assert unlimited.acquire() == 0.0 and sleeps == [2.0, 4.0]


def test_provider_applies_the_configured_rate_limit() -> None:
    sleeps: list[float] = []
    gemini = provider(response({}), sleeps=sleeps, gemini_requests_per_minute=10)
    gemini.extract(make_request())
    gemini.extract(make_request())
    assert sleeps == [6.0]


def test_rate_limit_queueing_is_not_counted_as_model_latency() -> None:
    gemini = GeminiProvider(settings(gemini_requests_per_minute=200), client=FakeClient(response({})))
    gemini.extract(make_request())
    started = time.perf_counter()
    second = gemini.extract(make_request())
    assert time.perf_counter() - started >= 0.25  # really queued for the next 0.3 s slot
    assert second.duration_ms < 100


def test_api_key_is_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    gemini = provider(api_error(503, "UNAVAILABLE"), gemini_api_key="sk-secret-value-123", llm_max_retries=0)
    with pytest.raises(ProviderUnavailableError) as info:
        gemini.extract(make_request())
    assert "sk-secret-value-123" not in caplog.text and "sk-secret-value-123" not in info.value.message
    assert "sk-secret-value-123" not in json.dumps(gemini.describe())


def test_missing_key_is_a_configuration_error_naming_the_variable() -> None:
    with pytest.raises(ConfigurationError) as info:
        GeminiProvider(Settings(app_mode="live", llm_provider="gemini", gemini_api_key=None))
    assert "GEMINI_API_KEY" in info.value.message and info.value.code == "missing_api_key"


def test_live_gemini_without_key_degrades_health_and_never_falls_back(make_client: Any) -> None:
    from tests.conftest import ingest

    client = make_client(app_mode="live", llm_provider="gemini", gemini_api_key=None)
    health = client.get("/api/health").json()
    assert health["status"] == "degraded" and not health["live_ready"]
    assert health["ai"]["provider"] == "gemini" and health["ai"]["model"] == MODEL
    assert any("GEMINI_API_KEY" in issue for issue in health["issues"])
    email = ingest(client, "e01_sharon_sep.eml")
    doc = client.get(f"/api/documents/{email['attachments'][0]['document_id']}").json()
    assert doc["status"] == "FAILED" and doc["error_code"] == "missing_api_key"
    assert doc["metadata"]["simulated"] is not True  # no fixture answer was used
    assert client.get("/api/excel/info").json()["documents"] == 0
