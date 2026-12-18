from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api.deps import get_ctx
from app.api.schemas import HealthOut
from app.context import AppContext, MisconfiguredProvider
from app.core.errors import AppError

router = APIRouter(tags=["health"])


@router.get("/api/health", response_model=HealthOut, summary="Service health, mode and configuration status")
def health(ctx: AppContext = Depends(get_ctx)) -> HealthOut:
    issues = list(ctx.startup_issues)
    try:
        with ctx.db_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        issues.append("Metadata database is not reachable.")
    try:
        workbook = ctx.excel.info()
    except AppError as exc:
        workbook = {"exists": ctx.excel.path.exists(), "error": exc.message}
        issues.append(exc.message)
    misconfigured = isinstance(ctx.provider, MisconfiguredProvider)
    if misconfigured:
        issues.append(ctx.provider.error.message)  # type: ignore[union-attr]
    settings = ctx.settings
    return HealthOut(
        status="degraded" if issues else "ok",
        mode=settings.app_mode,
        ai=ctx.provider.describe(),
        live_ready=settings.app_mode == "live" and not misconfigured,
        workbook=workbook,
        issues=issues,
        limits={
            "max_upload_mb": settings.max_upload_mb,
            "max_email_mb": settings.max_email_mb,
            "max_pdf_pages": settings.max_pdf_pages,
            "max_attachments_per_email": settings.max_attachments_per_email,
        },
    )
