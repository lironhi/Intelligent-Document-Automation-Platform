"""Mapping between validated extractions and Excel ledger rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.services.extraction.schema import ExtractedDocument
from app.services.validation.duplicates import business_keys
from app.services.validation.financial import ValidationIssue

LOCAL_TZ = ZoneInfo("Asia/Jerusalem")


@dataclass(frozen=True)
class LedgerContext:
    document_id: str
    source_filename: str
    email_message_id: str | None
    email_sender: str | None
    prompt_label: str | None
    ai_model: str | None
    approval: str  # "אוטומטי" | "אושר ידנית"


def build_ledger_rows(
    doc: ExtractedDocument, issues: list[ValidationIssue], ctx: LedgerContext
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    notes = "; ".join(i.message for i in issues if i.severity in ("warning", "error"))
    document_row: dict[str, Any] = {
        "document_id": ctx.document_id,
        "document_type": doc.document_type.value,
        "supplier_name": doc.supplier_name,
        "supplier_tax_id": doc.supplier_tax_id,
        "customer_name": doc.customer_name,
        "customer_tax_id": doc.customer_tax_id,
        "document_number": doc.document_number,
        "document_date": doc.document_date,
        "delivery_date": doc.delivery_date,
        "target_site": doc.target_site,
        "target_kitchen": doc.target_kitchen,
        "purchase_order_number": doc.purchase_order_number,
        "currency": doc.currency,
        "subtotal": doc.subtotal,
        "discount": doc.discount,
        "vat_rate": doc.vat_rate,
        "vat_amount": doc.vat_amount,
        "total_amount": doc.total_amount,
        "line_count": len(doc.line_items),
        "source_filename": ctx.source_filename,
        "email_message_id": ctx.email_message_id,
        "email_sender": ctx.email_sender,
        "processed_at": datetime.now(LOCAL_TZ).replace(tzinfo=None, microsecond=0),
        "prompt_version": ctx.prompt_label,
        "ai_model": ctx.ai_model,
        "approval": ctx.approval,
        "validation_notes": notes[:2000] or None,
    }
    line_rows = []
    for index, line in enumerate(doc.line_items, start=1):
        line_rows.append(
            {
                "document_id": ctx.document_id,
                "line_number": line.line_number or index,
                "product_name": line.product_name,
                "product_code": line.product_code,
                "description": line.description,
                "quantity": line.quantity,
                "unit_of_measure": line.unit_of_measure,
                "unit_price": line.unit_price,
                "discount": line.discount,
                "line_total": line.line_total,
                "vat_rate": line.vat_rate,
            }
        )
    return document_row, line_rows


def ledger_business_keys(row: dict[str, Any]) -> set[str]:
    return business_keys(
        supplier_tax_id=row.get("supplier_tax_id"),
        supplier_name=row.get("supplier_name"),
        document_type=row.get("document_type"),
        document_number=row.get("document_number"),
    )


def find_business_duplicate(documents: list[dict[str, Any]], keys: set[str]) -> str | None:
    if not keys:
        return None
    for row in documents:
        if ledger_business_keys(row) & keys:
            return row["document_id"]
    return None
