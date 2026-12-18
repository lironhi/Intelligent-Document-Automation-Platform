"""Filtered Excel extracts of the ledger.

The cumulative workbook stays the single source of truth and is never modified here: an extract is a
new file with the same Documents / DocumentLines layout, holding only the rows that match the
dashboard filters, plus a Summary sheet that states the filters and the totals of those rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.services.analytics.service import AnalyticsFilters, AnalyticsService
from app.services.excel.ledger import LOCAL_TZ
from app.services.excel.workbook import ExcelStore

DOCUMENT_TYPE_FILTER_LABELS = {"invoice": "חשבוניות בלבד", "delivery_note": "תעודות משלוח בלבד"}
FILE_TYPE_FILTER_LABELS = {"pdf": "PDF בלבד", "image": "תמונות בלבד (PNG / JPG)"}
_FILENAME_TYPE = {"invoice": "invoices", "delivery_note": "delivery_notes"}
_FILENAME_FILE = {"pdf": "pdf", "image": "images"}


@dataclass(frozen=True)
class LedgerExtract:
    filename: str
    content: bytes
    documents: int


def _day(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def period_label(f: AnalyticsFilters) -> str:
    if f.date_from and f.date_to:
        return f"{_day(f.date_from)} – {_day(f.date_to)}"
    if f.date_from:
        return f"מ-{_day(f.date_from)}"
    if f.date_to:
        return f"עד {_day(f.date_to)}"
    return "כל התקופה"


def extract_filename(f: AnalyticsFilters) -> str:
    """ASCII name that says what the file holds, e.g. financial_documents_2026-10-01_to_2026-12-31_invoices.xlsx."""
    parts = ["financial_documents"]
    if f.date_from and f.date_to:
        parts.append(f"{f.date_from.isoformat()}_to_{f.date_to.isoformat()}")
    elif f.date_from:
        parts.append(f"from_{f.date_from.isoformat()}")
    elif f.date_to:
        parts.append(f"until_{f.date_to.isoformat()}")
    if f.document_type in _FILENAME_TYPE:
        parts.append(_FILENAME_TYPE[f.document_type])
    if f.file_type in _FILENAME_FILE:
        parts.append(_FILENAME_FILE[f.file_type])
    if f.supplier or f.site or f.product:
        parts.append("filtered")
    if len(parts) == 1:
        parts.append("all")
    return "_".join(parts) + ".xlsx"


def build_extract(excel: ExcelStore, analytics: AnalyticsService, f: AnalyticsFilters) -> LedgerExtract:
    documents, lines, totals = analytics.extract(f)
    options = analytics.filter_options()
    suppliers = {o["key"]: o["label"] for o in options["suppliers"]}
    sites = {o["key"]: o["label"] for o in options["sites"]}

    summary: list[tuple[str, Any]] = [
        ("ייצוא מסונן מקובץ המסמכים הפיננסיים", "Filtered extract of the financial documents ledger"),
        ("נוצר ב-", datetime.now(LOCAL_TZ).strftime("%d/%m/%Y %H:%M")),
        ("מקור", excel.path.name),
        ("", None),
        ("סינון", None),
        ("תקופה (לפי תאריך המסמך)", period_label(f)),
        ("ספק", suppliers.get(f.supplier, f.supplier) if f.supplier else "כל הספקים"),
        ("אתר", sites.get(f.site, f.site) if f.site else "כל האתרים"),
        ("סוג מסמך", DOCUMENT_TYPE_FILTER_LABELS.get(f.document_type or "", "חשבוניות ותעודות משלוח")),
        ("סוג קובץ", FILE_TYPE_FILTER_LABELS.get(f.file_type or "", "כל הקבצים")),
        ("", None),
        ("תוצאה", None),
        ("מסמכים", len(documents)),
        ("חשבוניות", totals["invoices"]),
        ("תעודות משלוח", totals["delivery_notes"]),
        ("שורות מוצרים", len(lines)),
        ('סה"כ הוצאות בש"ח (חשבוניות, כולל מע"מ)', totals["total_spend"] or 0.0),
        ('מע"מ בש"ח (חשבוניות)', totals["total_vat"] or 0.0),
    ]
    other_currencies = {c: v for c, v in totals["spend_by_currency"].items() if c != totals["currency"]}
    for currency, amount in other_currencies.items():
        summary.append((f'הוצאות במטבע {currency} (לא כלולות בסכום בש"ח)', amount))
    summary += [
        ("", None),
        ("הערות", None),
        ("הוצאות", "מחושבות מחשבוניות בלבד; תעודות משלוח אינן נספרות כדי שאותה רכישה לא תיספר פעמיים."),
        ("מקור האמת", f"קובץ זה הוא תמצית לקריאה בלבד. הקובץ המצטבר {excel.path.name} נשאר מקור האמת."),
    ]
    content = excel.render_extract(documents, lines, summary)
    return LedgerExtract(filename=extract_filename(f), content=content, documents=len(documents))
