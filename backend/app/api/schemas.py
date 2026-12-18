"""Typed API response / request models (drive the OpenAPI documentation)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class ErrorResponse(BaseModel):
    error: ErrorBody


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    413: {"model": ErrorResponse},
    415: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}


# --- Health ------------------------------------------------------------------------------


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    mode: Literal["demo", "live"]
    ai: dict[str, Any]
    live_ready: bool
    workbook: dict[str, Any]
    issues: list[str]
    limits: dict[str, Any]


# --- Processing events & documents ----------------------------------------------------------


class EventOut(BaseModel):
    id: int
    step: str
    status: str
    message: str
    duration_ms: int | None
    created_at: datetime


class EmailRef(BaseModel):
    id: int
    subject: str | None
    sender: str | None
    message_id: str | None
    sent_at: datetime | None


class DocumentSummaryOut(BaseModel):
    id: int
    public_id: str | None
    status: str
    document_type: str | None
    original_filename: str
    supplier_name: str | None
    document_number: str | None
    document_date: str | None
    target_site: str | None
    total_amount: str | None
    currency: str | None
    errors: int
    warnings: int
    error_message: str | None
    error_code: str | None = None
    email_subject: str | None
    created_at: datetime
    in_excel: bool


class DocumentListOut(BaseModel):
    items: list[DocumentSummaryOut]
    total: int
    status_counts: dict[str, int]


class DocumentDetailOut(BaseModel):
    id: int
    public_id: str | None
    status: str
    document_type: str | None
    original_filename: str
    content_type: str
    size_bytes: int
    page_count: int | None
    created_at: datetime
    updated_at: datetime
    email: EmailRef | None
    data_source: Literal["excel", "extraction_draft"] | None = Field(
        description="excel = committed ledger values; extraction_draft = AI output not (yet) committed"
    )
    data: dict[str, Any] | None
    issues: list[dict[str, Any]]
    metadata: dict[str, Any]
    duplicate_of: dict[str, Any] | None
    duplicate_reason: str | None
    error_code: str | None
    error_message: str | None
    excel_committed_at: datetime | None
    reviewed_at: datetime | None
    review_note: str | None
    raw_response: dict[str, Any] | None
    events: list[EventOut]
    notices: list[str]


class ReviewIn(BaseModel):
    data: dict[str, Any] = Field(description="Corrected document in the canonical extraction format")
    note: str | None = Field(default=None, max_length=2000)
    accept_with_errors: bool = False


class ReviewOut(BaseModel):
    status: str
    issues: list[dict[str, Any]]


class DeleteIn(BaseModel):
    document_ids: list[int] = Field(min_length=1, max_length=500)


class DeleteOut(BaseModel):
    deleted: list[str] = Field(description="Public IDs of the deleted documents")
    excel_rows_removed: int = Field(description="Rows removed from the Documents sheet")
    emails_deleted: int = Field(description="Emails removed because no document was left in them")


# --- Emails --------------------------------------------------------------------------------


class AttachmentOut(BaseModel):
    position: int
    filename: str
    content_type: str
    size_bytes: int
    accepted: bool
    ignore_reason: str | None
    document_id: int | None
    document_public_id: str | None
    document_status: str | None


class EmailOut(BaseModel):
    id: int
    message_id: str | None
    sender: str | None
    recipients: str | None
    subject: str | None
    sent_at: datetime | None
    received_at: datetime
    body_text: str | None
    source: str
    status: str
    duplicate_of_email_id: int | None
    attachments: list[AttachmentOut]


class EmailExampleAttachment(BaseModel):
    position: int
    filename: str | None
    content_type: str
    size_bytes: int
    previewable: bool


class EmailExampleOut(BaseModel):
    key: str
    title: str
    scenario: str
    tags: list[str]
    sender: str | None
    recipients: str | None
    subject: str | None
    sent_at: datetime | None
    message_id: str | None
    body_text: str | None
    attachments: list[EmailExampleAttachment]


# --- Prompts -------------------------------------------------------------------------------


class PromptVersionOut(BaseModel):
    id: int
    prompt_id: int
    version_number: int
    content: str
    change_note: str | None
    status: str
    created_by: str | None
    created_at: datetime
    activated_at: datetime | None
    documents_processed: int


class PromptOut(BaseModel):
    id: int
    key: str
    name: str
    description: str | None
    active_version: PromptVersionOut | None
    version_count: int
    draft_count: int


class PromptVersionIn(BaseModel):
    content: str = Field(min_length=1, max_length=20_000)
    change_note: str | None = Field(default=None, max_length=1000)
    created_by: str | None = Field(default=None, max_length=128)


class ActivationOut(BaseModel):
    id: int
    version_id: int
    version_number: int | None
    previous_version_number: int | None
    action: str
    created_at: datetime


# --- Playground ----------------------------------------------------------------------------


class PlaygroundOut(BaseModel):
    status: str
    filename: str
    media_type: str | None
    prompt: dict[str, Any]
    data: dict[str, Any] | None
    raw_response: dict[str, Any] | None
    issues: list[dict[str, Any]]
    metadata: dict[str, Any]
    events: list[dict[str, Any]]
    error_code: str | None
    error_message: str | None
    production_duplicate: dict[str, Any] | None
    isolation_notice: str


# --- Regression ----------------------------------------------------------------------------


class DatasetOut(BaseModel):
    key: str
    name: str
    description: str
    cases: list[dict[str, Any]]


class RegressionRunIn(BaseModel):
    prompt_version_id: int
    dataset_key: str


class RegressionRunOut(BaseModel):
    id: int
    prompt_version_id: int
    prompt_version_number: int | None
    prompt_status: str | None
    dataset_key: str
    status: str
    mode: str
    provider: str
    model: str
    total_cases: int
    completed_cases: int
    metrics: dict[str, Any] | None
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None


class RegressionRunDetailOut(RegressionRunOut):
    cases: list[dict[str, Any]]
    baseline: dict[str, Any] | None
