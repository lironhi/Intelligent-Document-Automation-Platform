from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import presenters
from app.api.deps import get_ctx, get_session
from app.api.documents import _ledger_index
from app.context import AppContext
from app.models import DocumentRecord, DocumentStatus, EmailRecord
from app.services.analytics.export import build_extract
from app.services.analytics.service import AnalyticsFilters

router = APIRouter(prefix="/api/analytics", tags=["analytics"])
excel_router = APIRouter(prefix="/api/excel", tags=["excel"])


def filters(
    date_from: date | None = None,
    date_to: date | None = None,
    supplier: str | None = Query(default=None, max_length=200),
    site: str | None = Query(default=None, max_length=200),
    document_type: str | None = Query(default=None, pattern="^(invoice|delivery_note)$"),
    product: str | None = Query(default=None, max_length=400),
    file_type: str | None = Query(default=None, pattern="^(pdf|image)$"),
) -> AnalyticsFilters:
    return AnalyticsFilters(
        date_from=date_from,
        date_to=date_to,
        supplier=supplier,
        site=site,
        document_type=document_type,
        product=product,
        file_type=file_type,
    )


@router.get("/summary", summary="Headline KPIs computed from the Excel ledger")
def summary(
    f: AnalyticsFilters = Depends(filters), ctx: AppContext = Depends(get_ctx), session: Session = Depends(get_session)
) -> dict[str, Any]:
    needs_review = session.scalar(
        select(func.count())
        .select_from(DocumentRecord)
        .where(DocumentRecord.status == DocumentStatus.NEEDS_REVIEW.value)
    )
    return ctx.analytics.summary(f, needs_review=needs_review or 0)


@router.get("/suppliers", summary="Invoice spending by supplier")
def suppliers(f: AnalyticsFilters = Depends(filters), ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    return ctx.analytics.by_supplier(f)


@router.get("/sites", summary="Invoice spending by site")
def sites(f: AnalyticsFilters = Depends(filters), ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    return ctx.analytics.by_site(f)


@router.get("/monthly", summary="Monthly invoice spending and document counts")
def monthly(f: AnalyticsFilters = Depends(filters), ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    return ctx.analytics.monthly(f)


@router.get("/price-trends", summary="Product price series; without `product` returns the available series")
def price_trends(f: AnalyticsFilters = Depends(filters), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    products = ctx.analytics.products(f.without_type_and_product())
    trend = ctx.analytics.price_trend(f, f.product) if f.product else None
    return {"products": products, "trend": trend}


@router.get("/delivery-notes", summary="Delivery-note activity (reported separately from spending)")
def delivery_notes(f: AnalyticsFilters = Depends(filters), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.analytics.delivery_notes(f)


@router.get("/filters", summary="Available filter values")
def filter_options(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.analytics.filter_options()


@router.get("/recent", summary="Most recent document processing activity")
def recent(
    limit: int = Query(default=8, ge=1, le=50),
    ctx: AppContext = Depends(get_ctx),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    records = list(session.scalars(select(DocumentRecord).order_by(DocumentRecord.updated_at.desc()).limit(limit)))
    emails = {
        e.id: e
        for e in session.scalars(
            select(EmailRecord).where(EmailRecord.id.in_([r.email_id for r in records if r.email_id]))
        )
    }
    ledger = _ledger_index(ctx)
    return [
        presenters.summary(r, emails.get(r.email_id) if r.email_id else None, ledger) | {"updated_at": r.updated_at}
        for r in records
    ]


@excel_router.get("/download", summary="Download the cumulative Excel workbook")
def download(ctx: AppContext = Depends(get_ctx)) -> Response:
    content = ctx.excel.read_bytes()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{ctx.excel.path.name}"',
            "Cache-Control": "no-store",
        },
    )


@excel_router.get(
    "/export",
    summary="Download a filtered extract of the ledger",
    description="A new workbook with the ledger's sheets holding only the rows that match the analytics filters, "
    "plus a Summary sheet. The cumulative workbook itself is not modified.",
)
def export(f: AnalyticsFilters = Depends(filters), ctx: AppContext = Depends(get_ctx)) -> Response:
    extract = build_extract(ctx.excel, ctx.analytics, f)
    return Response(
        content=extract.content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{extract.filename}"',
            "Cache-Control": "no-store",
            "X-Document-Count": str(extract.documents),
        },
    )


@excel_router.get("/info", summary="Workbook size, modification time and row counts")
def info(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.excel.info()
