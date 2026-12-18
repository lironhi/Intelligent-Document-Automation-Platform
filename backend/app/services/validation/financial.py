"""Deterministic validation of extracted documents, independent of the LLM.

Severity semantics:
* error   -> the document cannot be committed automatically; it goes to NEEDS_REVIEW.
* warning -> committed, but the note is stored next to the record in Excel.
* info    -> informational only.

Amount checks are tiered: differences within the rounding tolerance pass, differences up to
``ROUNDING_WARNING_LIMIT`` (agorot rounding, per-line VAT rounding) are warnings, larger
differences are errors.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from app.core.text import is_valid_israeli_tax_id
from app.services.extraction.schema import DocumentType, ExtractedDocument

Severity = Literal["error", "warning", "info"]

ROUNDING_WARNING_LIMIT = Decimal("1.00")
VAT_18_FROM = date(2025, 1, 1)  # Israeli standard VAT rate rose from 17% to 18% on 1 Jan 2025
KNOWN_VAT_RATES = {Decimal("0"), Decimal("17"), Decimal("18")}


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    severity: Severity
    message: str
    field: str | None = None
    expected: str | None = None
    actual: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)


@dataclass
class ValidationReport:
    issues: list[ValidationIssue]

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def passed(self) -> bool:
        return not self.errors

    def to_list(self) -> list[dict[str, str | None]]:
        return [i.to_dict() for i in self.issues]


def _fmt(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:,.2f}"


def _tolerance(items: int = 1) -> Decimal:
    return max(Decimal("0.05"), Decimal("0.005") * items)  # rounding errors are absolute (agorot)


def _compare(
    issues: list[ValidationIssue],
    *,
    code: str,
    field: str,
    label: str,
    expected: Decimal,
    actual: Decimal,
    items: int = 1,
) -> None:
    diff = abs(expected - actual)
    if diff <= _tolerance(items):
        return
    severity: Severity = "warning" if diff <= ROUNDING_WARNING_LIMIT else "error"
    suffix = " (הפרש עיגול קטן)" if severity == "warning" else ""
    issues.append(
        ValidationIssue(
            code=code,
            severity=severity,
            field=field,
            message=f"{label}: מחושב {_fmt(expected)}, מופיע במסמך {_fmt(actual)}, הפרש {_fmt(diff)}{suffix}",
            expected=_fmt(expected),
            actual=_fmt(actual),
        )
    )


def validate_document(doc: ExtractedDocument, *, today: date | None = None) -> ValidationReport:
    today = today or date.today()
    issues: list[ValidationIssue] = []
    is_invoice = doc.document_type == DocumentType.INVOICE
    is_delivery = doc.document_type == DocumentType.DELIVERY_NOTE

    def require(field: str, label: str, severity: Severity) -> None:
        if getattr(doc, field) in (None, ""):
            issues.append(
                ValidationIssue(code="missing_field", severity=severity, field=field, message=f"חסר שדה: {label}")
            )

    # --- Required fields ---------------------------------------------------------------
    require("supplier_name", "שם ספק", "error")
    if is_invoice:
        require("document_number", "מספר חשבונית", "error")
        require("document_date", "תאריך חשבונית", "error")
        require("total_amount", 'סה"כ לתשלום', "error")
        require("supplier_tax_id", "ח.פ. ספק", "warning")
        require("currency", "מטבע", "warning")
    elif is_delivery:
        require("document_number", "מספר תעודת משלוח", "warning")
        require("document_date", "תאריך תעודה", "warning")
    if not doc.line_items:
        issues.append(
            ValidationIssue(
                code="no_line_items",
                severity="error" if is_delivery else "warning",
                field="line_items",
                message="לא זוהו שורות מוצרים במסמך",
            )
        )

    # --- Identifiers ---------------------------------------------------------------------
    for field, label in (("supplier_tax_id", "ח.פ. ספק"), ("customer_tax_id", "ח.פ. לקוח")):
        value = getattr(doc, field)
        if value and not is_valid_israeli_tax_id(value):
            issues.append(
                ValidationIssue(
                    code="invalid_tax_id",
                    severity="warning",
                    field=field,
                    message=f"{label} '{value}' אינו עובר בדיקת ספרת ביקורת",
                    actual=value,
                )
            )

    # --- Dates -------------------------------------------------------------------------
    if doc.document_date:
        if doc.document_date > today + timedelta(days=1):
            issues.append(
                ValidationIssue(
                    code="future_date",
                    severity="warning",
                    field="document_date",
                    message=f"תאריך המסמך ({doc.document_date:%d/%m/%Y}) הוא בעתיד",
                )
            )
        if doc.document_date < date(2015, 1, 1):
            issues.append(
                ValidationIssue(
                    code="old_date",
                    severity="warning",
                    field="document_date",
                    message=f"תאריך המסמך ({doc.document_date:%d/%m/%Y}) ישן באופן חריג",
                )
            )
    if doc.document_date and doc.delivery_date and abs((doc.delivery_date - doc.document_date).days) > 60:
        issues.append(
            ValidationIssue(
                code="delivery_date_far",
                severity="warning",
                field="delivery_date",
                message="תאריך האספקה רחוק ביותר מ-60 יום מתאריך המסמך",
            )
        )

    # --- VAT rate ------------------------------------------------------------------------
    if doc.vat_rate is not None:
        if doc.vat_rate not in KNOWN_VAT_RATES:
            issues.append(
                ValidationIssue(
                    code="unusual_vat_rate",
                    severity="warning",
                    field="vat_rate",
                    message=f'שיעור מע"מ {doc.vat_rate}% אינו שיעור מוכר בישראל',
                )
            )
        elif doc.document_date and doc.vat_rate != 0:
            expected_rate = Decimal("18") if doc.document_date >= VAT_18_FROM else Decimal("17")
            if doc.vat_rate != expected_rate:
                issues.append(
                    ValidationIssue(
                        code="vat_rate_date_mismatch",
                        severity="warning",
                        field="vat_rate",
                        message=f'שיעור מע"מ {doc.vat_rate}% אינו תואם לתאריך המסמך (צפוי {expected_rate}%)',
                    )
                )

    # --- Line arithmetic -----------------------------------------------------------------
    for index, line in enumerate(doc.line_items, start=1):
        label = f"שורה {line.line_number or index}"
        if not line.product_name:
            issues.append(
                ValidationIssue(
                    code="line_missing_product",
                    severity="warning",
                    field=f"line_items[{index}].product_name",
                    message=f"{label}: חסר שם מוצר",
                )
            )
        if line.quantity is not None and line.quantity <= 0:
            issues.append(
                ValidationIssue(
                    code="line_non_positive_quantity",
                    severity="warning",
                    field=f"line_items[{index}].quantity",
                    message=f"{label}: כמות {line.quantity} אינה חיובית",
                )
            )
        if line.quantity is not None and line.unit_price is not None and line.line_total is not None:
            expected = line.quantity * line.unit_price - (line.discount or Decimal("0"))
            _compare(
                issues,
                code="line_total_mismatch",
                field=f"line_items[{index}].line_total",
                label=f'{label}: כמות × מחיר − הנחה ≠ סה"כ שורה',
                expected=expected.quantize(Decimal("0.01")),
                actual=line.line_total,
            )

    # --- Document totals -----------------------------------------------------------------
    has_financials = any(v is not None for v in (doc.subtotal, doc.vat_amount, doc.total_amount))
    line_totals = [line.line_total for line in doc.line_items]
    if doc.subtotal is not None and line_totals and all(t is not None for t in line_totals):
        _compare(
            issues,
            code="subtotal_mismatch",
            field="subtotal",
            label='סכום השורות ≠ סה"כ לפני מע"מ',
            expected=sum(line_totals, Decimal("0")),  # type: ignore[arg-type]
            actual=doc.subtotal,
            items=len(line_totals),
        )
    discount = doc.discount or Decimal("0")
    if doc.subtotal is not None and doc.vat_rate is not None and doc.vat_amount is not None:
        expected_vat = ((doc.subtotal - discount) * doc.vat_rate / Decimal("100")).quantize(Decimal("0.01"))
        _compare(
            issues,
            code="vat_mismatch",
            field="vat_amount",
            label=f'מע"מ {doc.vat_rate}%',
            expected=expected_vat,
            actual=doc.vat_amount,
            items=max(len(doc.line_items), 1),
        )
    if doc.subtotal is not None and doc.vat_amount is not None and doc.total_amount is not None:
        _compare(
            issues,
            code="total_mismatch",
            field="total_amount",
            label='סה"כ לפני מע"מ − הנחה + מע"מ ≠ סה"כ לתשלום',
            expected=doc.subtotal - discount + doc.vat_amount,
            actual=doc.total_amount,
        )
    if doc.total_amount is not None and doc.total_amount < 0:
        issues.append(
            ValidationIssue(
                code="negative_total",
                severity="warning",
                field="total_amount",
                message="הסכום לתשלום שלילי (ייתכן שזו חשבונית זיכוי)",
            )
        )
    if has_financials and doc.currency is None and not is_invoice:
        issues.append(
            ValidationIssue(code="missing_currency", severity="warning", field="currency", message="לא צוין מטבע")
        )
    if is_delivery and not has_financials:
        issues.append(
            ValidationIssue(
                code="delivery_note_without_prices",
                severity="info",
                message="תעודת משלוח ללא מחירים - תקין, נרשמות כמויות בלבד",
            )
        )

    # --- Notes from the model ----------------------------------------------------------
    for note in doc.extraction_warnings:
        issues.append(ValidationIssue(code="ai_note", severity="warning", message=f"הערת מודל: {note}"))

    return ValidationReport(issues=issues)
