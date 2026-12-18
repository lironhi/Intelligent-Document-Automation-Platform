from __future__ import annotations

import pytest

from app.core.config import Settings


def test_cors_origins_accept_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:8080, http://localhost:5173")
    assert Settings().cors_origins == ["http://localhost:8080", "http://localhost:5173"]


def test_cors_origins_accept_json_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", '["http://a.example"]')
    assert Settings().cors_origins == ["http://a.example"]


def test_blank_optional_values_are_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("LLM_INPUT_PRICE_PER_MTOK", "")
    settings = Settings()
    assert settings.anthropic_api_key is None and settings.llm_input_price_per_mtok is None
    assert settings.app_mode == "demo"


def test_gemini_is_the_default_provider_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LLM_PROVIDER", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    settings = Settings()
    assert (settings.llm_provider, settings.llm_model) == ("gemini", "gemini-3.1-flash-lite")
    assert settings.gemini_api_key is None and settings.api_key_env_name == "GEMINI_API_KEY"
    assert settings.model_prices("gemini-3.1-flash-lite") is not None


def test_model_default_follows_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_MODEL", "")
    assert Settings().llm_model == "claude-opus-5-5"
    monkeypatch.setenv("LLM_MODEL", "claude-sonnet-5-5")
    assert Settings().llm_model == "claude-sonnet-5-5"
