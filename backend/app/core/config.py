"""Application configuration loaded from environment variables (and an optional .env file)."""

from __future__ import annotations

import json
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_DIR.parent

# Default model per provider when LLM_MODEL is not set.
DEFAULT_MODELS = {"gemini": "gemini-3.1-flash-lite", "anthropic": "claude-opus-5-5"}

# Public paid-tier list prices (USD per million tokens: input, output incl. thinking) used for cost
# *estimates* only. Sources: Google AI and Anthropic pricing pages. Unknown models get no estimate.
KNOWN_MODEL_PRICES_USD_PER_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    "gemini-3.1-flash-lite": (Decimal("0.25"), Decimal("1.50")),
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-opus-5": (Decimal("5"), Decimal("25")),
    "claude-opus-4-8": (Decimal("5"), Decimal("25")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "claude-sonnet-5": (Decimal("2"), Decimal("10")),
    "claude-sonnet-4-6": (Decimal("3"), Decimal("15")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
    "claude-haiku-4-5": (Decimal("1"), Decimal("5")),
}
# Cache reads are billed as a fraction of the input price: 0.05x on Opus 5.5 / Sonnet 5.5, 0.1x on most
# other models (Gemini 3.1 Flash-Lite: $0.025 vs $0.25). Anthropic 5-minute cache writes are 1.25x.
CACHE_READ_PRICE_MULTIPLIER: dict[str, Decimal] = {
    "claude-opus-5-5": Decimal("0.05"),
    "claude-sonnet-5-5": Decimal("0.05"),
}
DEFAULT_CACHE_READ_PRICE_MULTIPLIER = Decimal("0.1")
CACHE_WRITE_PRICE_MULTIPLIER = Decimal("1.25")

# Models that accept the server-side refusal fallback (`fallbacks: "default"`).
MODELS_WITH_SERVER_FALLBACK = {
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
    "claude-fable-5-2",
    "claude-fable-5-1",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Mode -------------------------------------------------------------------------
    app_mode: Literal["demo", "live"] = Field(
        default="demo",
        description="demo = deterministic fixture responses for bundled samples; live = real LLM provider.",
    )

    # --- Storage ----------------------------------------------------------------------
    data_dir: Path = _REPO_ROOT / "data"
    fixtures_dir: Path = _REPO_ROOT / "fixtures"

    # --- LLM provider -----------------------------------------------------------------
    llm_provider: Literal["gemini", "anthropic"] = "gemini"
    llm_model: str = ""  # empty = DEFAULT_MODELS[llm_provider]
    # Reasoning effort: Anthropic `effort`; Gemini `thinking_level` (low / medium / high).
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_max_tokens: int = Field(default=16000, ge=1024, le=64000)
    llm_timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_refusal_fallback: bool = True  # Anthropic only: server-side fallback to another Claude model
    gemini_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    # Gemini free tier: client-side spacing of requests (0 = no limit) and the longest server-requested
    # wait we accept before retrying a 429. Free-tier limits are per project; see Google AI Studio.
    gemini_requests_per_minute: int = Field(default=10, ge=0, le=10_000)
    gemini_max_retry_wait_seconds: float = Field(default=60.0, ge=0, le=600)
    # Tokens per page image: high = 1120, medium = 560, low = 280. auto = high for scans and photos,
    # medium when a reliable PDF text layer is sent as well.
    gemini_media_resolution: Literal["auto", "low", "medium", "high"] = "auto"
    # Optional price overrides (USD per 1M tokens) for cost estimates.
    llm_input_price_per_mtok: Decimal | None = None
    llm_output_price_per_mtok: Decimal | None = None

    # --- Document limits --------------------------------------------------------------
    max_upload_mb: float = Field(default=15, gt=0, le=50)
    max_email_mb: float = Field(default=30, gt=0, le=100)
    max_attachments_per_email: int = Field(default=10, ge=1, le=50)
    max_pdf_pages: int = Field(default=6, ge=1, le=30)
    image_max_edge_px: int = Field(default=1568, ge=512, le=4000)

    # --- HTTP -------------------------------------------------------------------------
    # NoDecode: accept a plain comma-separated value (CORS_ORIGINS=http://a,http://b), not only JSON.
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:8080",
        "http://127.0.0.1:5173",
    ]
    log_level: str = "INFO"

    # --- Background processing --------------------------------------------------------
    regression_concurrency: int = Field(default=3, ge=1, le=8)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                return json.loads(text)
            return [v.strip() for v in text.split(",") if v.strip()]
        return value

    @field_validator(
        "gemini_api_key", "anthropic_api_key", "llm_input_price_per_mtok", "llm_output_price_per_mtok", mode="before"
    )
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _default_model_for_provider(self) -> Settings:
        if not self.llm_model.strip():
            self.llm_model = DEFAULT_MODELS[self.llm_provider]
        return self

    @property
    def provider_api_key(self) -> SecretStr | None:
        return self.gemini_api_key if self.llm_provider == "gemini" else self.anthropic_api_key

    @property
    def api_key_env_name(self) -> str:
        return "GEMINI_API_KEY" if self.llm_provider == "gemini" else "ANTHROPIC_API_KEY"

    # --- Derived paths ----------------------------------------------------------------
    @cached_property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @cached_property
    def workbook_path(self) -> Path:
        return self.data_dir / "financial_documents.xlsx"

    @cached_property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    @property
    def max_email_bytes(self) -> int:
        return int(self.max_email_mb * 1024 * 1024)

    def model_prices(self, model: str) -> tuple[Decimal, Decimal] | None:
        if self.llm_input_price_per_mtok is not None and self.llm_output_price_per_mtok is not None:
            return self.llm_input_price_per_mtok, self.llm_output_price_per_mtok
        return KNOWN_MODEL_PRICES_USD_PER_MTOK.get(model)

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
