"""Provider interface separating the application from a concrete AI vendor."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol


@dataclass(frozen=True)
class ImageInput:
    media_type: str  # image/png | image/jpeg
    data: bytes
    page_number: int


@dataclass(frozen=True)
class ProviderRequest:
    system_prompt: str
    user_text: str
    images: list[ImageInput]
    output_schema: dict[str, Any]
    document_sha256: str
    filename: str
    has_text_layer: bool = False  # a reliable PDF text layer is included in user_text


@dataclass
class ProviderUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_creation_input_tokens: int | None = None
    cache_read_input_tokens: int | None = None


@dataclass
class ProviderResponse:
    payload: dict[str, Any]
    provider: str
    model: str
    simulated: bool
    duration_ms: int
    usage: ProviderUsage = field(default_factory=ProviderUsage)
    estimated_cost_usd: Decimal | None = None
    request_id: str | None = None
    notes: list[str] = field(default_factory=list)


class ExtractionProvider(Protocol):
    name: str
    model: str
    simulated: bool

    def extract(self, request: ProviderRequest) -> ProviderResponse:
        """Return a JSON payload that should follow ``request.output_schema``.

        Implementations raise subclasses of ``app.core.errors.ExtractionError`` on failure and never
        fabricate a payload.
        """
        ...

    def describe(self) -> dict[str, Any]:
        """Non-sensitive description for the health endpoint."""
        ...
