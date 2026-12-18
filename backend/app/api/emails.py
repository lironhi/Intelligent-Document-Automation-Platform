from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_ctx, get_session
from app.api.schemas import ERROR_RESPONSES, AttachmentOut, EmailExampleAttachment, EmailExampleOut, EmailOut
from app.context import AppContext
from app.core.errors import AppError, NotFoundError, PayloadTooLargeError
from app.models import DocumentRecord, EmailRecord
from app.services.documents.files import sniff_media_type
from app.services.email.ingestion import email_status
from app.services.email.parser import parse_email

router = APIRouter(prefix="/api/emails", tags=["emails"], responses=ERROR_RESPONSES)

_KEY_RE = re.compile(r"^[a-z0-9_-]{1,64}$")


def _email_out(session: Session, email: EmailRecord) -> EmailOut:
    doc_ids = [a.document_id for a in email.attachments if a.document_id]
    docs = (
        {d.id: d for d in session.scalars(select(DocumentRecord).where(DocumentRecord.id.in_(doc_ids)))}
        if doc_ids
        else {}
    )
    attachments = []
    for att in email.attachments:
        doc = docs.get(att.document_id) if att.document_id else None
        attachments.append(
            AttachmentOut(
                position=att.position,
                filename=att.filename,
                content_type=att.content_type,
                size_bytes=att.size_bytes,
                accepted=att.accepted,
                ignore_reason=att.ignore_reason,
                document_id=doc.id if doc else None,
                document_public_id=doc.public_id if doc else None,
                document_status=doc.status if doc else None,
            )
        )
    return EmailOut(
        id=email.id,
        message_id=email.message_id,
        sender=email.sender,
        recipients=email.recipients,
        subject=email.subject,
        sent_at=email.sent_at,
        received_at=email.received_at,
        body_text=email.body_text,
        source=email.source,
        status=email_status(email, list(docs.values())),
        duplicate_of_email_id=email.duplicate_of_email_id,
        attachments=attachments,
    )


async def _read_payload(request: Request, max_bytes: int) -> bytes:
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        if upload is None or isinstance(upload, str):
            raise AppError("Send the .eml file in a multipart field named 'file'.", code="missing_file")
        data = await upload.read(max_bytes + 1)
    else:
        data = b""
        async for chunk in request.stream():
            data += chunk
            if len(data) > max_bytes:
                break
    if len(data) > max_bytes:
        raise PayloadTooLargeError(
            f"The email exceeds the {max_bytes / 1_048_576:.0f} MB limit.", code="email_too_large"
        )
    return data


@router.post(
    "/ingest",
    response_model=EmailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a real RFC 822 / MIME email (.eml) with its attachments",
    description=(
        "Send the raw message either as the request body (Content-Type: message/rfc822) or as a multipart "
        "upload in a field named `file`. With `wait=true` (default) all attachments are processed before the "
        "response; with `wait=false` processing continues in the background and the email can be polled."
    ),
)
async def ingest_email(
    request: Request,
    response: Response,
    wait: bool = Query(default=True),
    source: str = Query(default="api", pattern="^(api|upload|simulator)$"),
    ctx: AppContext = Depends(get_ctx),
) -> EmailOut:
    raw = await _read_payload(request, ctx.settings.max_email_bytes)
    email_id = await run_in_threadpool(
        ctx.ingestion.ingest, raw, source=source, submit=None if wait else ctx.submit_document_job
    )
    if not wait:
        response.status_code = status.HTTP_202_ACCEPTED
    with ctx.session_factory() as session:
        email = session.get(EmailRecord, email_id)
        assert email is not None
        return _email_out(session, email)


@router.get("", response_model=list[EmailOut], summary="Recently ingested emails")
def list_emails(
    limit: int = Query(default=50, ge=1, le=500), session: Session = Depends(get_session)
) -> list[EmailOut]:
    emails = session.scalars(select(EmailRecord).order_by(EmailRecord.id.desc()).limit(limit))
    return [_email_out(session, e) for e in emails]


# --- Example emails (Email Simulator) ----------------------------------------------------------


def _catalog(ctx: AppContext) -> list[dict[str, Any]]:
    path = ctx.settings.fixtures_dir / "emails" / "catalog.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["examples"]


def _example_path(ctx: AppContext, key: str) -> tuple[dict[str, Any], Path]:
    if not _KEY_RE.fullmatch(key):
        raise NotFoundError("Example email not found.")
    root = (ctx.settings.fixtures_dir / "emails").resolve()
    for entry in _catalog(ctx):
        if entry["key"] == key:
            path = (root / entry["file"]).resolve()
            if path.is_relative_to(root) and path.exists():
                return entry, path
    raise NotFoundError("Example email not found.")


def _example_out(entry: dict[str, Any], raw: bytes) -> EmailExampleOut:
    parsed = parse_email(raw)
    return EmailExampleOut(
        key=entry["key"],
        title=entry["title"],
        scenario=entry["scenario"],
        tags=entry.get("tags", []),
        sender=parsed.sender,
        recipients=parsed.recipients,
        subject=parsed.subject,
        sent_at=parsed.sent_at,
        message_id=parsed.message_id,
        body_text=parsed.text_body,
        attachments=[
            EmailExampleAttachment(
                position=i,
                filename=a.filename,
                content_type=a.content_type,
                size_bytes=len(a.payload),
                previewable=sniff_media_type(a.payload) is not None and not a.is_inline_image,
            )
            for i, a in enumerate(parsed.attachments, start=1)
        ],
    )


@router.get("/examples", response_model=list[EmailExampleOut], summary="Pre-loaded example emails")
def list_examples(ctx: AppContext = Depends(get_ctx)) -> list[EmailExampleOut]:
    out = []
    for entry in _catalog(ctx):
        try:
            _, path = _example_path(ctx, entry["key"])
            out.append(_example_out(entry, path.read_bytes()))
        except AppError:
            continue
    return out


@router.get("/examples/{key}/raw", summary="Raw .eml of an example email")
def example_raw(key: str, ctx: AppContext = Depends(get_ctx)) -> Response:
    _, path = _example_path(ctx, key)
    return Response(
        content=path.read_bytes(),
        media_type="message/rfc822",
        headers={"Content-Disposition": f'attachment; filename="{key}.eml"'},
    )


@router.get("/examples/{key}/attachments/{position}", summary="Preview an attachment of an example email")
def example_attachment(key: str, position: int, ctx: AppContext = Depends(get_ctx)) -> Response:
    _, path = _example_path(ctx, key)
    parsed = parse_email(path.read_bytes())
    if position < 1 or position > len(parsed.attachments):
        raise NotFoundError("Attachment not found.")
    payload = parsed.attachments[position - 1].payload
    media_type = sniff_media_type(payload)
    if media_type is None:
        raise AppError("This attachment type cannot be previewed.", code="not_previewable")
    return Response(
        content=payload,
        media_type=media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )


@router.get("/{email_id}", response_model=EmailOut, summary="Ingested email with per-attachment processing status")
def get_email(email_id: int, session: Session = Depends(get_session)) -> EmailOut:
    email = session.get(EmailRecord, email_id)
    if email is None:
        raise NotFoundError("Email not found.")
    return _email_out(session, email)
