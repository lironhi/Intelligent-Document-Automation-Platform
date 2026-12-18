from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_ctx
from app.api.schemas import ERROR_RESPONSES, PlaygroundOut
from app.context import AppContext
from app.core.db import session_scope
from app.core.errors import AppError, PayloadTooLargeError
from app.models import PromptVersion
from app.services.excel.ledger import find_business_duplicate
from app.services.prompts.service import resolve_snapshot
from app.services.validation.duplicates import business_keys

router = APIRouter(prefix="/api/playground", tags=["playground"], responses=ERROR_RESPONSES)

ISOLATION_NOTICE = "Playground run: nothing was written to the Excel workbook or to the production document list."


@router.post(
    "/extract",
    response_model=PlaygroundOut,
    summary="Run the normal extraction pipeline on an uploaded file without touching production data",
)
async def extract(
    file: UploadFile = File(..., description="PDF, PNG or JPEG"),
    prompt_version_id: int | None = Form(default=None, description="Defaults to the active version"),
    ctx: AppContext = Depends(get_ctx),
) -> PlaygroundOut:
    limit = ctx.settings.max_upload_bytes
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise PayloadTooLargeError(
            f"The file exceeds the {ctx.settings.max_upload_mb:.0f} MB limit.", code="file_too_large"
        )
    with session_scope(ctx.session_factory) as session:
        prompt = resolve_snapshot(session, prompt_version_id)
        prompt_status = session.get_one(PromptVersion, prompt.version_id).status
    filename = file.filename or "upload"
    result = await run_in_threadpool(ctx.analyzer.analyze, content, filename, prompt)

    production_duplicate = None
    if result.extraction is not None:
        keys = business_keys(
            supplier_tax_id=result.extraction.supplier_tax_id,
            supplier_name=result.extraction.supplier_name,
            document_type=result.extraction.document_type.value,
            document_number=result.extraction.document_number,
        )
        try:
            existing = find_business_duplicate(ctx.excel.snapshot().documents, keys)
        except AppError:
            existing = None
        if existing:
            production_duplicate = {
                "document_id": existing,
                "reason": "Same supplier, type and number already in Excel",
            }

    return PlaygroundOut(
        status=result.status.value,
        filename=result.detected.safe_name if result.detected else filename,
        media_type=result.detected.media_type if result.detected else None,
        prompt={
            "version_id": prompt.version_id,
            "label": prompt.label,
            "version_number": prompt.version_number,
            "status": prompt_status,
        },
        data=result.extraction.to_json_dict() if result.extraction else None,
        raw_response=result.raw_payload,
        issues=result.report.to_list() if result.report else [],
        metadata=result.metadata(),
        events=[e.to_dict() for e in result.events],
        error_code=result.error_code,
        error_message=result.error_message,
        production_duplicate=production_duplicate,
        isolation_notice=ISOLATION_NOTICE,
    )
