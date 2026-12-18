"""Extraction engine: prompt assembly -> provider call -> strict schema validation."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError

from app.core.errors import ProviderResponseError
from app.services.documents.preprocess import PreparedDocument
from app.services.extraction.prompting import build_system_prompt, build_user_text
from app.services.extraction.providers.base import ExtractionProvider, ProviderRequest, ProviderResponse
from app.services.extraction.schema import LLM_OUTPUT_JSON_SCHEMA, ExtractedDocument, parse_extraction


@dataclass(frozen=True)
class PromptSnapshot:
    version_id: int
    prompt_key: str
    version_number: int
    content: str

    @property
    def label(self) -> str:
        return f"{self.prompt_key} v{self.version_number}"


@dataclass
class ExtractionOutcome:
    document: ExtractedDocument
    response: ProviderResponse


def _schema_error_summary(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {"field": ".".join(str(p) for p in err["loc"]), "problem": err["msg"]}
        for err in exc.errors(include_url=False)[:10]
    ]


class ExtractionEngine:
    def __init__(self, provider: ExtractionProvider):
        self.provider = provider

    def extract(
        self, prepared: PreparedDocument, prompt: PromptSnapshot, *, sha256: str, filename: str
    ) -> ExtractionOutcome:
        request = ProviderRequest(
            system_prompt=build_system_prompt(prompt.content),
            user_text=build_user_text(prepared, filename),
            images=prepared.images,
            output_schema=LLM_OUTPUT_JSON_SCHEMA,
            document_sha256=sha256,
            filename=filename,
            has_text_layer=bool(prepared.text_layer),
        )
        response = self.provider.extract(request)
        try:
            document = parse_extraction(response.payload)
        except ValidationError as exc:
            problems = _schema_error_summary(exc)
            raise ProviderResponseError(
                "The AI response did not pass the strict extraction schema: "
                + "; ".join(f"{p['field']}: {p['problem']}" for p in problems[:3]),
                code="ai_schema_violation",
                details={"problems": problems},
            ) from exc
        return ExtractionOutcome(document=document, response=response)
