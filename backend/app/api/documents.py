from __future__ import annotations

from collections import Counter
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import presenters
from app.api.deps import get_ctx, get_session
from app.api.schemas import (
    ERROR_RESPONSES,
    DeleteIn,
    DeleteOut,
    DocumentDetailOut,
    DocumentListOut,
    EventOut,
    ReviewIn,
    ReviewOut,
)
from app.context import AppContext
from app.core.errors import AppError, NotFoundError
from app.core.text import normalize_for_compare
from app.models import DocumentRecord, EmailRecord, PromptVersion

router = APIRouter(prefix="/api/documents", tags=["documents"], responses=ERROR_RESPONSES)

SortField = Literal["created_at", "document_date", "supplier_name", "total_amount", "status", "original_filename"]


def _ledger_index(ctx: AppContext) -> dict[str, tuple[dict[str, Any], list[dict[str, Any]]]]:
    try:
        snapshot = ctx.excel.snapshot()
    except AppError:
        return {}
    lines_by_doc: dict[str, list[dict[str, Any]]] = {}
    for line in snapshot.lines:
        lines_by_doc.setdefault(line["document_id"], []).append(line)
    return {
        d["document_id"]: (d, sorted(lines_by_doc.get(d["document_id"], []), key=lambda x: x.get("line_number") or 0))
        for d in snapshot.documents
    }


def _get_record(session: Session, document_id: int) -> DocumentRecord:
    record = session.get(DocumentRecord, document_id)
    if record is None:
        raise NotFoundError("Document not found.")
    return record


@router.get("", response_model=DocumentListOut, summary="List processed documents with search, filters and sorting")
def list_documents(
    q: str | None = Query(default=None, max_length=200, description="Search supplier, number, file name, site"),
    status: str | None = Query(default=None, description="Comma-separated statuses"),
    document_type: str | None = None,
    sort: SortField = "created_at",
    order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    ctx: AppContext = Depends(get_ctx),
    session: Session = Depends(get_session),
) -> DocumentListOut:
    records = list(session.scalars(select(DocumentRecord).order_by(DocumentRecord.id.desc())))
    emails = {e.id: e for e in session.scalars(select(EmailRecord))}
    ledger = _ledger_index(ctx)
    rows = [presenters.summary(r, emails.get(r.email_id) if r.email_id else None, ledger) for r in records]
    status_counts = Counter(r["status"] for r in rows)
    if status:
        wanted = {s.strip().upper() for s in status.split(",") if s.strip()}
        rows = [r for r in rows if r["status"] in wanted]
    if document_type:
        rows = [r for r in rows if r["document_type"] == document_type]
    if q:
        needle = normalize_for_compare(q)
        rows = [
            r
            for r in rows
            if needle
            in normalize_for_compare(
                " ".join(
                    str(r.get(k) or "")
                    for k in (
                        "supplier_name",
                        "document_number",
                        "original_filename",
                        "target_site",
                        "public_id",
                        "email_subject",
                    )
                )
            )
        ]

    def sort_key(row: dict[str, Any]) -> tuple[int, Any]:
        value = row.get(sort)
        if sort == "total_amount" and value is not None:
            value = float(value)
        return (value is None, value if value is not None else "")

    rows.sort(key=sort_key, reverse=order == "desc")
    if order == "desc":  # keep empty values last in both directions
        rows.sort(key=lambda r: r.get(sort) is None)
    total = len(rows)
    return DocumentListOut(items=rows[offset : offset + limit], total=total, status_counts=dict(status_counts))


@router.post(
    "/delete",
    response_model=DeleteOut,
    summary="Permanently delete documents",
    description="Removes the documents' Excel rows (Documents and DocumentLines), processing records, stored files "
    "and the emails left without any document. Documents still being processed are refused (409).",
)
def delete_documents(body: DeleteIn, ctx: AppContext = Depends(get_ctx)) -> DeleteOut:
    result = ctx.processor.delete_documents(body.document_ids)
    return DeleteOut(
        deleted=result.deleted, excel_rows_removed=result.excel_rows_removed, emails_deleted=result.emails_deleted
    )


@router.delete("/{document_id}", response_model=DeleteOut, summary="Permanently delete one document")
def delete_document(document_id: int, ctx: AppContext = Depends(get_ctx)) -> DeleteOut:
    return delete_documents(DeleteIn(document_ids=[document_id]), ctx)


@router.get("/{document_id}", response_model=DocumentDetailOut, summary="Document details, extracted data and history")
def get_document(
    document_id: int, ctx: AppContext = Depends(get_ctx), session: Session = Depends(get_session)
) -> DocumentDetailOut:
    record = _get_record(session, document_id)
    ledger = _ledger_index(ctx)
    source, data = presenters.document_data(record, ledger)
    notices: list[str] = []
    if record.status == "COMPLETED" and source != "excel":
        notices.append(
            "This document is marked as committed but its row was not found in the Excel workbook "
            "(it may have been edited manually). Showing the processing draft instead."
        )
    email = session.get(EmailRecord, record.email_id) if record.email_id else None
    prompt_label = None
    if record.prompt_version_id:
        version = session.get(PromptVersion, record.prompt_version_id)
        prompt_label = f"{version.prompt.key} v{version.version_number}" if version else None
    duplicate_of = None
    if record.duplicate_of_document_id:
        original = session.get(DocumentRecord, record.duplicate_of_document_id)
        if original:
            duplicate_of = {"id": original.id, "public_id": original.public_id, "status": original.status}
    return DocumentDetailOut(
        id=record.id,
        public_id=record.public_id,
        status=record.status,
        document_type=record.document_type,
        original_filename=record.original_filename,
        content_type=record.content_type,
        size_bytes=record.size_bytes,
        page_count=record.page_count,
        created_at=record.created_at,
        updated_at=record.updated_at,
        email=(
            {
                "id": email.id,
                "subject": email.subject,
                "sender": email.sender,
                "message_id": email.message_id,
                "sent_at": email.sent_at,
            }
            if email
            else None
        ),
        data_source=source,  # type: ignore[arg-type]
        data=data,
        issues=presenters.loads(record.validation_json) or [],
        metadata=presenters.metadata(record, prompt_label),
        duplicate_of=duplicate_of,
        duplicate_reason=record.duplicate_reason,
        error_code=record.error_code,
        error_message=record.error_message,
        excel_committed_at=record.excel_committed_at,
        reviewed_at=record.reviewed_at,
        review_note=record.review_note,
        raw_response=presenters.loads(record.raw_response_json),
        events=[EventOut(**presenters.event_out(e)) for e in record.events],
        notices=notices,
    )


@router.get("/{document_id}/file", summary="Original document file (inline preview)")
def get_document_file(
    document_id: int, ctx: AppContext = Depends(get_ctx), session: Session = Depends(get_session)
) -> FileResponse:
    record = _get_record(session, document_id)
    path = ctx.storage.path_for(record.storage_key)
    return FileResponse(
        path,
        media_type=record.content_type,
        filename=record.original_filename,
        content_disposition_type="inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get("/{document_id}/processing-history", response_model=list[EventOut], summary="Processing events")
def processing_history(document_id: int, session: Session = Depends(get_session)) -> list[EventOut]:
    record = _get_record(session, document_id)
    return [EventOut(**presenters.event_out(e)) for e in record.events]


@router.post(
    "/{document_id}/review", response_model=ReviewOut, summary="Approve a NEEDS_REVIEW document with corrections"
)
def review_document(document_id: int, body: ReviewIn, ctx: AppContext = Depends(get_ctx)) -> ReviewOut:
    status, issues = ctx.processor.approve_review(
        document_id, body.data, note=body.note, accept_with_errors=body.accept_with_errors
    )
    return ReviewOut(status=status, issues=issues)


@router.post("/{document_id}/retry", response_model=DocumentDetailOut, summary="Reprocess a FAILED document")
def retry_document(
    document_id: int,
    wait: bool = Query(default=True, description="Process synchronously before responding"),
    ctx: AppContext = Depends(get_ctx),
    session: Session = Depends(get_session),
) -> DocumentDetailOut:
    ctx.processor.prepare_retry(document_id)
    if wait:
        ctx.processor.process(document_id)
    else:
        ctx.submit_document_job(lambda: ctx.processor.process(document_id))
    session.expire_all()
    return get_document(document_id, ctx, session)
