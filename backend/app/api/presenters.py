"""Shape database records and ledger rows into API responses."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

from app.models import DocumentRecord, DocumentStatus, EmailRecord, ProcessingEvent
from app.services.extraction.schema import DOCUMENT_FIELDS, LINE_FIELDS


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    return value


def ledger_to_data(document: dict[str, Any], lines: list[dict[str, Any]]) -> dict[str, Any]:
    data = {name: _plain(document.get(name)) for name in DOCUMENT_FIELDS}
    data["line_items"] = [
        {"line_number": line.get("line_number"), **{name: _plain(line.get(name)) for name in LINE_FIELDS}}
        for line in lines
    ]
    data["extraction_warnings"] = []
    return data


def loads(value: str | None) -> Any:
    return json.loads(value) if value else None


def issue_counts(record: DocumentRecord) -> tuple[int, int]:
    issues = loads(record.validation_json) or []
    return (
        sum(1 for i in issues if i.get("severity") == "error"),
        sum(1 for i in issues if i.get("severity") == "warning"),
    )


def document_data(
    record: DocumentRecord, ledger: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]]
) -> tuple[str | None, dict[str, Any] | None]:
    """Committed documents are read from Excel (source of truth); others from the extraction draft."""
    if record.status == DocumentStatus.COMPLETED.value and record.public_id in ledger:
        doc, lines = ledger[record.public_id]
        return "excel", ledger_to_data(doc, lines)
    draft = loads(record.extraction_json)
    return ("extraction_draft", draft) if draft else (None, None)


def summary(record: DocumentRecord, email: EmailRecord | None, ledger: dict[str, Any]) -> dict[str, Any]:
    source, data = document_data(record, ledger)
    data = data or {}
    errors, warnings = issue_counts(record)
    reason = record.error_message or record.duplicate_reason
    if reason is None and record.status == DocumentStatus.NEEDS_REVIEW.value:
        first_error = next((i for i in loads(record.validation_json) or [] if i.get("severity") == "error"), None)
        reason = first_error["message"] if first_error else None
    return {
        "id": record.id,
        "public_id": record.public_id,
        "status": record.status,
        "document_type": data.get("document_type") or record.document_type,
        "original_filename": record.original_filename,
        "supplier_name": data.get("supplier_name"),
        "document_number": data.get("document_number"),
        "document_date": data.get("document_date"),
        "target_site": data.get("target_site"),
        "total_amount": data.get("total_amount"),
        "currency": data.get("currency"),
        "errors": errors,
        "warnings": warnings,
        "error_message": reason,
        "error_code": record.error_code,
        "email_subject": email.subject if email else None,
        "created_at": record.created_at,
        "in_excel": source == "excel",
    }


def event_out(event: ProcessingEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "step": event.step,
        "status": event.status,
        "message": event.message,
        "duration_ms": event.duration_ms,
        "created_at": event.created_at,
    }


def metadata(record: DocumentRecord, prompt_label: str | None) -> dict[str, Any]:
    return {
        "mode": record.mode,
        "provider": record.provider,
        "model": record.model,
        "simulated": record.provider == "demo-fixtures" if record.provider else None,
        "prompt_version_id": record.prompt_version_id,
        "prompt_label": prompt_label,
        "input_strategy": record.input_strategy,
        "duration_ms": record.duration_ms,
        "llm_duration_ms": record.llm_duration_ms,
        "input_tokens": record.input_tokens,
        "output_tokens": record.output_tokens,
        "estimated_cost_usd": record.estimated_cost_usd,
        "sha256": record.sha256,
    }
