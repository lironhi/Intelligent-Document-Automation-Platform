"""The reusable document pipeline shared by email ingestion, the Playground and regression runs.

``DocumentAnalyzer.analyze`` performs steps that never touch production data:
file validation -> preprocessing -> AI extraction -> schema validation -> classification ->
deterministic financial validation. Persistence (duplicates, Excel, history) is layered on top by
the production processor only.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.core.errors import AppError, ExtractionError
from app.models import DocumentStatus
from app.services.documents.files import DetectedFile, detect_file
from app.services.documents.preprocess import PreparedDocument, prepare_document
from app.services.extraction.engine import ExtractionEngine, PromptSnapshot
from app.services.extraction.providers.base import ProviderResponse
from app.services.extraction.schema import DocumentType, ExtractedDocument
from app.services.validation.financial import ValidationReport, validate_document

StatusCallback = Callable[[DocumentStatus], None]


@dataclass
class StepEvent:
    step: str
    status: str  # ok | info | warning | error
    message: str
    duration_ms: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"step": self.step, "status": self.status, "message": self.message, "duration_ms": self.duration_ms}


@dataclass
class AnalysisResult:
    status: DocumentStatus
    prompt: PromptSnapshot
    events: list[StepEvent] = field(default_factory=list)
    detected: DetectedFile | None = None
    prepared: PreparedDocument | None = None
    extraction: ExtractedDocument | None = None
    raw_payload: dict[str, Any] | None = None
    report: ValidationReport | None = None
    provider_response: ProviderResponse | None = None
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int = 0

    def metadata(self) -> dict[str, Any]:
        response = self.provider_response
        usage = response.usage if response else None
        return {
            "prompt_version_id": self.prompt.version_id,
            "prompt_label": self.prompt.label,
            "provider": response.provider if response else None,
            "model": response.model if response else None,
            "simulated": response.simulated if response else None,
            "llm_duration_ms": response.duration_ms if response else None,
            "duration_ms": self.duration_ms,
            "input_tokens": usage.input_tokens if usage else None,
            "output_tokens": usage.output_tokens if usage else None,
            "cache_read_input_tokens": usage.cache_read_input_tokens if usage else None,
            "estimated_cost_usd": str(response.estimated_cost_usd)
            if response and response.estimated_cost_usd is not None
            else None,
            "request_id": response.request_id if response else None,
            "page_count": self.prepared.page_count if self.prepared else None,
            "input_strategy": self.prepared.input_strategy if self.prepared else None,
            "text_layer": self.prepared.text_quality.reason if self.prepared else None,
            "provider_notes": response.notes if response else [],
        }


class DocumentAnalyzer:
    def __init__(self, settings: Settings, engine: ExtractionEngine):
        self.settings = settings
        self.engine = engine

    def analyze(
        self,
        content: bytes,
        filename: str,
        prompt: PromptSnapshot,
        *,
        on_status: StatusCallback | None = None,
    ) -> AnalysisResult:
        started = time.perf_counter()
        result = AnalysisResult(status=DocumentStatus.PROCESSING, prompt=prompt)

        def finish(status: DocumentStatus) -> AnalysisResult:
            result.status = status
            result.duration_ms = int((time.perf_counter() - started) * 1000)
            return result

        def fail(step: str, exc: AppError, status: DocumentStatus = DocumentStatus.FAILED) -> AnalysisResult:
            result.error_code = exc.code
            result.error_message = exc.message
            result.events.append(StepEvent(step, "error", exc.message))
            return finish(status)

        # 1. File validation -----------------------------------------------------------
        try:
            result.detected = detect_file(content, filename, self.settings.max_upload_bytes)
        except AppError as exc:
            return fail("file_validation", exc, DocumentStatus.UNSUPPORTED)
        detected = result.detected
        result.events.append(
            StepEvent(
                "file_validation",
                "ok",
                f"{detected.media_type}, {detected.size / 1024:.0f} KB, sha256 {detected.sha256[:12]}…",
            )
        )
        for warning in detected.warnings:
            result.events.append(StepEvent("file_validation", "warning", warning))

        # 2. Preprocessing ---------------------------------------------------------------
        if on_status:
            on_status(DocumentStatus.PROCESSING)
        t0 = time.perf_counter()
        try:
            result.prepared = prepare_document(
                content,
                detected.media_type,
                max_pages=self.settings.max_pdf_pages,
                max_edge_px=self.settings.image_max_edge_px,
            )
        except AppError as exc:
            return fail("preprocessing", exc)
        prepared = result.prepared
        result.events.append(
            StepEvent(
                "preprocessing",
                "ok",
                f"{prepared.page_count} page(s); input: {prepared.input_strategy.replace('_', ' ')}; "
                f"text layer: {prepared.text_quality.reason}",
                int((time.perf_counter() - t0) * 1000),
            )
        )
        for warning in prepared.warnings:
            result.events.append(StepEvent("preprocessing", "info", warning))

        # 3. AI extraction + strict schema ---------------------------------------------------
        t0 = time.perf_counter()
        try:
            outcome = self.engine.extract(prepared, prompt, sha256=detected.sha256, filename=detected.safe_name)
        except ExtractionError as exc:
            return fail("ai_extraction", exc)
        result.provider_response = outcome.response
        result.raw_payload = outcome.response.payload
        result.extraction = outcome.document
        response = outcome.response
        tokens = (
            f", {response.usage.input_tokens} in / {response.usage.output_tokens} out tokens"
            if response.usage.input_tokens is not None
            else ""
        )
        source = (
            "simulated fixture response (DEMO MODE)" if response.simulated else f"{response.provider} {response.model}"
        )
        result.events.append(
            StepEvent(
                "ai_extraction",
                "ok",
                f"{source} with prompt {prompt.label}{tokens}; schema validated",
                int((time.perf_counter() - t0) * 1000),
            )
        )
        for note in response.notes:
            result.events.append(StepEvent("ai_extraction", "info", note))
        if on_status:
            on_status(DocumentStatus.EXTRACTED)

        # 4. Classification ----------------------------------------------------------------
        doc = outcome.document
        if doc.document_type == DocumentType.UNKNOWN:
            result.error_code = "not_invoice_or_delivery_note"
            result.error_message = "The document was classified as neither an invoice nor a delivery note."
            result.events.append(StepEvent("classification", "warning", result.error_message))
            return finish(DocumentStatus.UNSUPPORTED)
        result.events.append(StepEvent("classification", "ok", f"Classified as {doc.document_type.value}"))

        # 5. Deterministic validation --------------------------------------------------------
        result.report = validate_document(doc)
        errors, warnings = len(result.report.errors), len(result.report.warnings)
        if errors:
            result.events.append(
                StepEvent("validation", "warning", f"{errors} blocking issue(s), {warnings} warning(s): needs review")
            )
            return finish(DocumentStatus.NEEDS_REVIEW)
        result.events.append(StepEvent("validation", "ok", f"Passed with {warnings} warning(s)"))
        if on_status:
            on_status(DocumentStatus.VALIDATED)
        return finish(DocumentStatus.VALIDATED)
