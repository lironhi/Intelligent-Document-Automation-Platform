"""Production processing: the only code path that writes financial data to the Excel ledger."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import session_scope, utcnow
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import TERMINAL_STATUSES, DocumentRecord, DocumentStatus, EmailAttachment, EmailRecord, ProcessingEvent
from app.services.documents.storage import DocumentStorage
from app.services.excel.ledger import LedgerContext, build_ledger_rows, find_business_duplicate
from app.services.excel.workbook import SIMULATED_MODEL_LABEL, ExcelStore
from app.services.extraction.schema import DocumentType, ExtractedDocument
from app.services.pipeline import AnalysisResult, DocumentAnalyzer, StepEvent
from app.services.prompts.service import resolve_snapshot
from app.services.validation.duplicates import business_keys
from app.services.validation.financial import ValidationIssue, validate_document

logger = logging.getLogger(__name__)

HASH_DUPLICATE_ELIGIBLE = {
    DocumentStatus.COMPLETED.value,
    DocumentStatus.NEEDS_REVIEW.value,
    DocumentStatus.UNSUPPORTED.value,
    DocumentStatus.VALIDATED.value,
    DocumentStatus.EXTRACTED.value,
    DocumentStatus.PROCESSING.value,
}


@dataclass(frozen=True)
class DeletionResult:
    deleted: list[str]
    excel_rows_removed: int
    emails_deleted: int


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class ProductionProcessor:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        analyzer: DocumentAnalyzer,
        storage: DocumentStorage,
        excel: ExcelStore,
        mode: str,
    ):
        self.session_factory = session_factory
        self.analyzer = analyzer
        self.storage = storage
        self.excel = excel
        self.mode = mode

    # ------------------------------------------------------------------ helpers
    def _event(self, session: Session, doc: DocumentRecord, event: StepEvent) -> None:
        session.add(
            ProcessingEvent(
                document_id=doc.id,
                step=event.step,
                status=event.status,
                message=event.message[:4000],
                duration_ms=event.duration_ms,
            )
        )

    def _set_status(self, document_id: int, status: DocumentStatus) -> None:
        with session_scope(self.session_factory) as session:
            doc = session.get(DocumentRecord, document_id)
            if doc is not None:
                doc.status = status.value

    # ------------------------------------------------------------------ main entry point
    def process(self, document_id: int) -> str:
        """Process a RECEIVED document end-to-end. Never raises for document-level problems."""
        try:
            return self._process(document_id)
        except Exception as exc:  # last-resort guard so a document never stays stuck in PROCESSING
            logger.exception("Unexpected failure processing document %s", document_id)
            with session_scope(self.session_factory) as session:
                doc = session.get(DocumentRecord, document_id)
                if doc is not None:
                    doc.status = DocumentStatus.FAILED.value
                    doc.error_code = "internal_error"
                    doc.error_message = "Unexpected internal error while processing. See server logs."
                    self._event(session, doc, StepEvent("pipeline", "error", f"Internal error: {type(exc).__name__}"))
            return DocumentStatus.FAILED.value

    def _process(self, document_id: int) -> str:
        with session_scope(self.session_factory) as session:
            doc = session.get(DocumentRecord, document_id)
            if doc is None:
                raise NotFoundError("Document not found.")
            original = self._hash_duplicate_of(session, doc)
            if original is not None:
                doc.status = DocumentStatus.DUPLICATE.value
                doc.duplicate_of_document_id = original.id
                doc.duplicate_reason = f"קובץ זהה (SHA-256) כבר התקבל בעבר כמסמך {original.public_id}."
                self._event(session, doc, StepEvent("duplicate_check", "warning", doc.duplicate_reason))
                return doc.status
            self._event(session, doc, StepEvent("duplicate_check", "ok", "File hash not seen before"))
            prompt = resolve_snapshot(session)
            doc.status = DocumentStatus.PROCESSING.value
            doc.prompt_version_id = prompt.version_id
            doc.mode = self.mode
            storage_key, filename = doc.storage_key, doc.original_filename
            email = session.get(EmailRecord, doc.email_id) if doc.email_id else None
            email_message_id = email.message_id if email else None
            email_sender = email.sender if email else None
        content = self.storage.read(storage_key)

        result = self.analyzer.analyze(
            content, filename, prompt, on_status=lambda status: self._set_status(document_id, status)
        )

        with session_scope(self.session_factory) as session:
            doc = session.get(DocumentRecord, document_id)
            assert doc is not None
            self._store_analysis(session, doc, result)
            if result.status == DocumentStatus.VALIDATED and result.extraction is not None and result.report:
                self._commit_to_ledger(
                    session,
                    doc,
                    result.extraction,
                    result.report.issues,
                    email_message_id=email_message_id,
                    email_sender=email_sender,
                    approval="אוטומטי",
                    prompt_label=result.prompt.label,
                    model_label=self._model_label(result),
                )
            return doc.status

    @staticmethod
    def _model_label(result: AnalysisResult) -> str | None:
        response = result.provider_response
        if response is None:
            return None
        return SIMULATED_MODEL_LABEL if response.simulated else response.model

    def _hash_duplicate_of(self, session: Session, doc: DocumentRecord) -> DocumentRecord | None:
        return session.scalar(
            select(DocumentRecord)
            .where(
                DocumentRecord.sha256 == doc.sha256,
                DocumentRecord.id != doc.id,
                DocumentRecord.status.in_(HASH_DUPLICATE_ELIGIBLE),
            )
            .order_by(DocumentRecord.id)
            .limit(1)
        )

    def _store_analysis(self, session: Session, doc: DocumentRecord, result: AnalysisResult) -> None:
        meta = result.metadata()
        doc.status = result.status.value
        doc.page_count = meta["page_count"]
        doc.input_strategy = meta["input_strategy"]
        doc.provider = meta["provider"]
        doc.model = meta["model"]
        doc.duration_ms = meta["duration_ms"]
        doc.llm_duration_ms = meta["llm_duration_ms"]
        doc.input_tokens = meta["input_tokens"]
        doc.output_tokens = meta["output_tokens"]
        doc.estimated_cost_usd = meta["estimated_cost_usd"]
        doc.error_code = result.error_code
        doc.error_message = result.error_message
        if result.raw_payload is not None:
            doc.raw_response_json = _json(result.raw_payload)
        if result.extraction is not None:
            doc.extraction_json = _json(result.extraction.to_json_dict())
            doc.document_type = result.extraction.document_type.value
        if result.report is not None:
            doc.validation_json = _json(result.report.to_list())
        for event in result.events:
            self._event(session, doc, event)

    def _commit_to_ledger(
        self,
        session: Session,
        doc: DocumentRecord,
        extraction: ExtractedDocument,
        issues: list[ValidationIssue],
        *,
        email_message_id: str | None,
        email_sender: str | None,
        approval: str,
        prompt_label: str | None,
        model_label: str | None,
        raise_errors: bool = False,
    ) -> None:
        """Append to the ledger unless the business identity is already there.

        With ``raise_errors`` (manual review) a ledger failure is raised instead of marking the
        document FAILED, so the caller's transaction rolls back and the reviewer can approve again
        without losing the corrections (a FAILED document is retried from the AI step).
        """
        keys = business_keys(
            supplier_tax_id=extraction.supplier_tax_id,
            supplier_name=extraction.supplier_name,
            document_type=extraction.document_type.value,
            document_number=extraction.document_number,
        )
        try:
            # The duplicate check and the append are one step: processing (worker or synchronous
            # request) and review approvals run in different threads.
            with self.excel.write_lock:
                snapshot = self.excel.snapshot()
                duplicate_id = find_business_duplicate(snapshot.documents, keys)
                if duplicate_id:
                    doc.status = DocumentStatus.DUPLICATE.value
                    doc.duplicate_reason = f"אותו ספק, סוג מסמך ומספר מסמך כבר נרשמו באקסל כמסמך {duplicate_id}."
                    original = session.scalar(select(DocumentRecord).where(DocumentRecord.public_id == duplicate_id))
                    doc.duplicate_of_document_id = original.id if original else None
                    self._event(session, doc, StepEvent("duplicate_check", "warning", doc.duplicate_reason))
                    return
                if not keys:
                    self._event(
                        session,
                        doc,
                        StepEvent("duplicate_check", "info", "No document number: business-identity check skipped"),
                    )
                document_row, line_rows = build_ledger_rows(
                    extraction,
                    issues,
                    LedgerContext(
                        document_id=doc.public_id or f"DOC-{doc.id:06d}",
                        source_filename=doc.original_filename,
                        email_message_id=email_message_id,
                        email_sender=email_sender,
                        prompt_label=prompt_label,
                        ai_model=model_label,
                        approval=approval,
                    ),
                )
                self.excel.append_document(document_row, line_rows)
        except AppError as exc:
            if raise_errors:
                raise
            doc.status = DocumentStatus.FAILED.value
            doc.error_code = exc.code
            doc.error_message = exc.message
            self._event(session, doc, StepEvent("excel", "error", exc.message))
            return
        doc.status = DocumentStatus.COMPLETED.value
        doc.excel_committed_at = utcnow()
        self._event(
            session,
            doc,
            StepEvent(
                "excel", "ok", f"Appended to {self.excel.path.name}: 1 document row, {len(line_rows)} line row(s)"
            ),
        )

    # ------------------------------------------------------------------ review & retry
    def approve_review(
        self, document_id: int, corrected: dict[str, Any], *, note: str | None, accept_with_errors: bool
    ) -> tuple[str, list[dict[str, Any]]]:
        """Validate a corrected extraction and commit it. Returns (status, issues)."""
        with session_scope(self.session_factory) as session:
            doc = session.get(DocumentRecord, document_id)
            if doc is None:
                raise NotFoundError("Document not found.")
            if doc.status != DocumentStatus.NEEDS_REVIEW.value:
                raise ConflictError("Only documents with status NEEDS_REVIEW can be approved.")
            try:
                extraction = ExtractedDocument.model_validate(corrected)
            except ValidationError as exc:
                problems = [
                    {"field": ".".join(str(p) for p in e["loc"]), "problem": e["msg"]}
                    for e in exc.errors(include_url=False)
                ]
                raise AppError(
                    "Some corrected values are invalid.", code="review_invalid", details={"problems": problems}
                ) from exc
            if extraction.document_type == DocumentType.UNKNOWN:
                raise AppError("Choose invoice or delivery note before approving.", code="review_invalid_type")
            report = validate_document(extraction)
            if report.errors and not accept_with_errors:
                raise AppError(
                    "The corrected document still has blocking issues.",
                    code="review_validation_failed",
                    details={"issues": report.to_list()},
                )
            if report.errors and not (note and note.strip()):
                raise AppError(
                    "A note is required to approve a document with open issues.", code="review_note_required"
                )
            email = session.get(EmailRecord, doc.email_id) if doc.email_id else None
            doc.extraction_json = _json(extraction.to_json_dict())
            doc.validation_json = _json(report.to_list())
            doc.document_type = extraction.document_type.value
            doc.reviewed_at = utcnow()
            doc.review_note = (note or "").strip()[:2000] or None
            self._event(
                session,
                doc,
                StepEvent(
                    "review",
                    "ok",
                    "Approved by reviewer"
                    + (" with open issues" if report.errors else "")
                    + (f": {doc.review_note}" if doc.review_note else ""),
                ),
            )
            version = doc.prompt_version_id
            prompt_label = None
            if version:
                try:
                    prompt_label = resolve_snapshot(session, version).label
                except AppError:
                    prompt_label = None
            self._commit_to_ledger(
                session,
                doc,
                extraction,
                report.issues,
                email_message_id=email.message_id if email else None,
                email_sender=email.sender if email else None,
                approval="אושר ידנית" + (" (חריגה)" if report.errors else ""),
                prompt_label=prompt_label,
                model_label=(SIMULATED_MODEL_LABEL if doc.provider == "demo-fixtures" else doc.model),
                raise_errors=True,
            )
            return doc.status, report.to_list()

    def prepare_retry(self, document_id: int) -> None:
        with session_scope(self.session_factory) as session:
            doc = session.get(DocumentRecord, document_id)
            if doc is None:
                raise NotFoundError("Document not found.")
            if doc.status != DocumentStatus.FAILED.value:
                raise ConflictError("Only FAILED documents can be retried.")
            doc.status = DocumentStatus.RECEIVED.value
            doc.error_code = None
            doc.error_message = None
            self._event(session, doc, StepEvent("retry", "info", "Retry requested"))

    # ------------------------------------------------------------------ deletion
    def delete_documents(self, document_ids: list[int]) -> DeletionResult:
        """Permanently delete documents, e.g. test data or a document sent by mistake.

        Removes their rows from both Excel sheets (one atomic write; the previous file stays as ``.bak``),
        their processing records and history, stored files no other document uses, and emails left
        without any document, so the same email can be ingested again without being flagged as a
        duplicate. Documents that are still being processed are refused.
        """
        ids = sorted(set(document_ids))
        terminal = {s.value for s in TERMINAL_STATUSES}
        with session_scope(self.session_factory) as session:
            docs = list(session.scalars(select(DocumentRecord).where(DocumentRecord.id.in_(ids))))
            missing = sorted(set(ids) - {d.id for d in docs})
            if missing:
                raise NotFoundError(f"Document(s) not found: {', '.join(map(str, missing))}.")
            busy = [d.public_id or str(d.id) for d in docs if d.status not in terminal]
            if busy:
                raise ConflictError(
                    f"Still being processed, try again when processing ends: {', '.join(busy)}.",
                    code="document_busy",
                )
            ledger_ids = {d.public_id for d in docs if d.public_id}
            email_ids = {d.email_id for d in docs if d.email_id}
            storage_keys = {d.storage_key for d in docs}

            # Ledger first: if the workbook cannot be written (e.g. open in Excel) nothing is deleted.
            excel_rows = self.excel.remove_documents(ledger_ids)

            session.execute(
                update(DocumentRecord)
                .where(DocumentRecord.duplicate_of_document_id.in_(ids))
                .values(duplicate_of_document_id=None)
            )
            session.execute(
                update(EmailAttachment).where(EmailAttachment.document_id.in_(ids)).values(document_id=None)
            )
            for doc in docs:
                session.delete(doc)
            session.flush()

            still_used = set(
                session.scalars(select(DocumentRecord.email_id).where(DocumentRecord.email_id.in_(email_ids)))
            )
            empty_emails = sorted(email_ids - still_used)
            if empty_emails:
                session.execute(
                    update(EmailRecord)
                    .where(EmailRecord.duplicate_of_email_id.in_(empty_emails))
                    .values(duplicate_of_email_id=None)
                )
                for email in session.scalars(select(EmailRecord).where(EmailRecord.id.in_(empty_emails))):
                    session.delete(email)
            session.flush()
            shared = set(
                session.scalars(select(DocumentRecord.storage_key).where(DocumentRecord.storage_key.in_(storage_keys)))
            )

        for key in storage_keys - shared:
            try:
                self.storage.delete(key)
            except (OSError, NotFoundError):
                logger.warning("Could not remove the stored file of a deleted document")
        deleted = sorted(ledger_ids)
        logger.warning(
            "Deleted documents %s (%d Excel rows removed, %d emails deleted)",
            ", ".join(deleted),
            excel_rows,
            len(empty_emails),
        )
        return DeletionResult(deleted=deleted, excel_rows_removed=excel_rows, emails_deleted=len(empty_emails))
