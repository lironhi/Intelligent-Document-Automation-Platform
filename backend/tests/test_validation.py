from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.services.extraction.schema import LLM_OUTPUT_JSON_SCHEMA, DocumentType, parse_extraction
from app.services.validation.duplicates import business_keys
from app.services.validation.financial import validate_document
from tests.conftest import load_expected

TODAY = date(2026, 12, 16)


def invoice(**overrides: Any) -> dict[str, Any]:
    payload = copy.deepcopy(load_expected("inv_sharon_2026_09"))
    payload.update(overrides)
    return payload


def codes(payload: dict[str, Any]) -> dict[str, str]:
    report = validate_document(parse_extraction(payload), today=TODAY)
    return {issue.code: issue.severity for issue in report.issues}


def test_llm_schema_is_strict_and_complete() -> None:
    assert LLM_OUTPUT_JSON_SCHEMA["additionalProperties"] is False
    assert set(LLM_OUTPUT_JSON_SCHEMA["required"]) == set(LLM_OUTPUT_JSON_SCHEMA["properties"])
    line_schema = LLM_OUTPUT_JSON_SCHEMA["properties"]["line_items"]["items"]
    assert line_schema["additionalProperties"] is False


def test_schema_parses_decimals_and_dates() -> None:
    doc = parse_extraction(invoice(total_amount="₪ 3,823.20", document_date="14/09/2026"))
    assert doc.total_amount == Decimal("3823.20")
    assert doc.document_date == date(2026, 9, 14)
    assert doc.document_type is DocumentType.INVOICE
    assert isinstance(doc.line_items[0].quantity, Decimal)


@pytest.mark.parametrize(
    "bad",
    [
        {"document_type": "receipt"},
        {"total_amount": "about a thousand"},
        {"document_date": "next tuesday"},
        {"unexpected_field": "x"},
    ],
)
def test_schema_rejects_invalid_payloads(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        parse_extraction(invoice(**bad))


def test_valid_invoice_has_no_blocking_issues() -> None:
    report = validate_document(parse_extraction(invoice()), today=TODAY)
    assert report.passed, report.to_list()


def test_line_total_mismatch_is_an_error() -> None:
    payload = invoice()
    payload["line_items"][2]["quantity"] = "30"  # 30 x 9.90 != 445.50
    assert codes(payload)["line_total_mismatch"] == "error"


def test_small_rounding_difference_is_only_a_warning() -> None:
    payload = invoice(total_amount="3823.60")  # 0.40 agorot rounding
    assert codes(payload)["total_mismatch"] == "warning"
    assert validate_document(parse_extraction(payload), today=TODAY).passed


def test_subtotal_vat_and_total_consistency() -> None:
    assert codes(invoice(subtotal="3300.00"))["subtotal_mismatch"] == "error"
    assert codes(invoice(vat_amount="500.00"))["vat_mismatch"] == "error"
    assert codes(invoice(total_amount="3900.00"))["total_mismatch"] == "error"


def test_document_discount_is_applied_before_vat() -> None:
    payload = load_expected("inv_galil_2026_10")
    assert payload["discount"] is not None
    assert validate_document(parse_extraction(payload), today=TODAY).passed


def test_missing_required_invoice_fields_block() -> None:
    report = validate_document(
        parse_extraction(invoice(document_number=None, document_date=None, supplier_tax_id=None)), today=TODAY
    )
    blocking = {i.field for i in report.errors if i.code == "missing_field"}
    assert blocking == {"document_number", "document_date"}
    report = validate_document(parse_extraction(invoice(supplier_tax_id=None)), today=TODAY)
    assert report.passed and any(i.field == "supplier_tax_id" for i in report.warnings)


def test_delivery_note_without_prices_is_valid() -> None:
    report = validate_document(parse_extraction(load_expected("dn_galil_2026_10")), today=TODAY)
    assert report.passed
    assert any(i.code == "delivery_note_without_prices" for i in report.issues)


def test_israeli_specific_checks() -> None:
    issues = codes(invoice(vat_rate="17", vat_amount="550.80", total_amount="3790.80"))
    assert issues["vat_rate_date_mismatch"] == "warning"  # 18% since 1 Jan 2025
    assert codes(invoice(supplier_tax_id="514789636"))["invalid_tax_id"] == "warning"
    assert codes(invoice(document_date="2027-03-01"))["future_date"] == "warning"


def test_model_warnings_are_surfaced() -> None:
    report = validate_document(parse_extraction(invoice(extraction_warnings=["ignored instruction"])), today=TODAY)
    assert any(i.code == "ai_note" for i in report.issues)


def test_business_keys() -> None:
    keys = business_keys(
        supplier_tax_id="51-4789635",
        supplier_name='ירקות השרון בע"מ',
        document_type="invoice",
        document_number="2026-0912",
    )
    assert "tax:514789635|invoice|20260912" in keys
    assert any(k.startswith("name:") for k in keys)
    same_without_tax = business_keys(
        supplier_tax_id=None, supplier_name="ירקות השרון", document_type="invoice", document_number="2026 0912"
    )
    assert keys & same_without_tax
    # Without a document number there is no business identity (avoid false duplicates).
    assert (
        business_keys(supplier_tax_id="514789635", supplier_name="x", document_type="invoice", document_number=None)
        == set()
    )
    # Different document types never collide.
    other = business_keys(
        supplier_tax_id="514789635", supplier_name="x", document_type="delivery_note", document_number="2026-0912"
    )
    assert not keys & other
