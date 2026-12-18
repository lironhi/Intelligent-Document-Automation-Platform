"""Email ingestion: parse MIME, record the email, accept or ignore each attachment, process documents."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import PurePath
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import AppError, PayloadTooLargeError
from app.core.text import safe_filename
from app.models import DocumentRecord, DocumentStatus, EmailAttachment, EmailRecord, ProcessingEvent
from app.services.documents.files import detect_file, sha256_hex
from app.services.documents.storage import DocumentStorage
from app.services.email.parser import ParsedAttachment, ParsedEmail, parse_email

logger = logging.getLogger(__name__)

Submit = Callable[[Callable[[], Any]], Any]


class EmailIngestionService:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        storage: DocumentStorage,
        process_document: Callable[[int], str],
    ):
        self.settings = settings
        self.session_factory = session_factory
        self.storage = storage
        self.process_document = process_document

    def ingest(self, raw: bytes, *, source: str, submit: Submit | None = None) -> int:
        """Ingest one email. With ``submit`` the documents are processed in the background."""
        if len(raw) > self.settings.max_email_bytes:
            raise PayloadTooLargeError(
                f"The email is {len(raw) / 1_048_576:.1f} MB; the limit is {self.settings.max_email_mb:.0f} MB.",
                code="email_too_large",
            )
        parsed = parse_email(raw)
        email_id, document_ids = self._record(parsed, source)
        if submit is None:
            self.process_documents(document_ids)
        else:
            submit(lambda: self.process_documents(document_ids))
        return email_id

    def process_documents(self, document_ids: list[int]) -> None:
        for document_id in document_ids:
            self.process_document(document_id)

    def _find_previous_email(self, session: Session, parsed: ParsedEmail) -> EmailRecord | None:
        conditions = [EmailRecord.raw_sha256 == parsed.raw_sha256]
        if parsed.message_id:
            conditions.append(EmailRecord.message_id == parsed.message_id)
        return session.scalar(select(EmailRecord).where(or_(*conditions)).order_by(EmailRecord.id).limit(1))

    def _classify_attachment(self, attachment: ParsedAttachment, position: int) -> tuple[bool, str | None, Any]:
        # Ignore reasons are shown to finance users as stored, so they are written in Hebrew
        # (like duplicate reasons); unknown error codes fall back to the technical message.
        if attachment.is_inline_image:
            return False, "תמונה בגוף ההודעה (חתימה / לוגו) — אינה מסמך.", None
        if position > self.settings.max_attachments_per_email:
            return False, f"חריגה ממספר הקבצים המצורפים המרבי ({self.settings.max_attachments_per_email} להודעה).", None
        if not attachment.payload:
            return False, "הקובץ המצורף ריק.", None
        try:
            detected = detect_file(attachment.payload, attachment.filename, self.settings.max_upload_bytes)
        except AppError as exc:
            return False, self._ignore_reason(exc, attachment.filename), None
        return True, None, detected

    def _ignore_reason(self, exc: AppError, filename: str | None) -> str:
        ext = PurePath(filename or "").suffix.lower()
        suffix = f" ({ext})" if ext else ""
        reasons = {
            "empty_file": "הקובץ המצורף ריק.",
            "file_too_large": f"הקובץ גדול מהמותר (עד {self.settings.max_upload_mb:g} MB).",
            "blocked_extension": f"סוג קובץ חסום מטעמי אבטחה{suffix}.",
            "unsupported_content": "נתמכים רק מסמכי PDF, PNG ו-JPEG (תוכן הקובץ בפורמט אחר).",
            "unsupported_extension": f"נתמכים רק מסמכי PDF, PNG ו-JPEG{suffix}.",
        }
        return reasons.get(exc.code, exc.message)

    def _record(self, parsed: ParsedEmail, source: str) -> tuple[int, list[int]]:
        document_ids: list[int] = []
        with session_scope(self.session_factory) as session:
            previous = self._find_previous_email(session, parsed)
            record = EmailRecord(
                message_id=parsed.message_id,
                sender=parsed.sender,
                recipients=parsed.recipients,
                subject=parsed.subject,
                sent_at=parsed.sent_at,
                body_text=parsed.text_body,
                has_html_body=parsed.html_body is not None,
                raw_sha256=parsed.raw_sha256,
                raw_size=parsed.raw_size,
                source=source,
                duplicate_of_email_id=previous.id if previous else None,
            )
            session.add(record)
            session.flush()
            for position, attachment in enumerate(parsed.attachments, start=1):
                accepted, reason, detected = self._classify_attachment(attachment, position)
                display_name = safe_filename(attachment.filename, fallback=f"attachment-{position}")
                row = EmailAttachment(
                    email_id=record.id,
                    position=position,
                    filename=display_name,
                    content_type=attachment.content_type[:128],
                    size_bytes=len(attachment.payload),
                    sha256=sha256_hex(attachment.payload),
                    disposition=attachment.disposition,
                    accepted=accepted,
                    ignore_reason=reason,
                )
                session.add(row)
                if not accepted:
                    continue
                storage_key = self.storage.save(attachment.payload, detected.sha256, detected.extension)
                doc = DocumentRecord(
                    email_id=record.id,
                    original_filename=display_name,
                    content_type=detected.media_type,
                    size_bytes=detected.size,
                    sha256=detected.sha256,
                    storage_key=storage_key,
                    status=DocumentStatus.RECEIVED.value,
                    mode=self.settings.app_mode,
                )
                session.add(doc)
                session.flush()
                doc.public_id = f"DOC-{doc.id:06d}"
                row.document_id = doc.id
                session.add(
                    ProcessingEvent(
                        document_id=doc.id,
                        step="received",
                        status="ok",
                        message=f"Received from email {parsed.message_id or '(no Message-ID)'}: {display_name}",
                    )
                )
                document_ids.append(doc.id)
            if previous is not None:
                logger.info("Email %s was already ingested as #%s", parsed.message_id, previous.id)
            return record.id, document_ids


def email_status(email: EmailRecord, documents: list[DocumentRecord]) -> str:
    terminal = {
        s.value
        for s in (
            DocumentStatus.COMPLETED,
            DocumentStatus.NEEDS_REVIEW,
            DocumentStatus.DUPLICATE,
            DocumentStatus.UNSUPPORTED,
            DocumentStatus.FAILED,
        )
    }
    if any(doc.status not in terminal for doc in documents):
        return "PROCESSING"
    return "COMPLETED"
