from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from app.core.errors import ConflictError, ExcelStoreError
from app.services.excel.ledger import LedgerContext, build_ledger_rows, find_business_duplicate
from app.services.excel.workbook import DOCUMENTS_SHEET, LINES_SHEET, ExcelStore
from app.services.extraction.schema import parse_extraction
from tests.conftest import load_expected


def rows_for(case_id: str, document_id: str, **ctx_overrides: str):
    doc = parse_extraction(load_expected(case_id))
    ctx = LedgerContext(
        document_id=document_id,
        source_filename=f"{case_id}.pdf",
        email_message_id="<m@x>",
        email_sender="supplier@example",
        prompt_label="document_extraction v1",
        ai_model="simulated (demo)",
        approval="אוטומטי",
    )
    for key, value in ctx_overrides.items():
        object.__setattr__(ctx, key, value)
    return build_ledger_rows(doc, [], ctx)


@pytest.fixture
def store(tmp_path: Path) -> ExcelStore:
    store = ExcelStore(tmp_path / "financial_documents.xlsx")
    assert store.ensure_workbook() is True
    return store


def test_workbook_is_created_with_sheets_headers_and_layout(store: ExcelStore) -> None:
    wb = load_workbook(store.path)
    assert wb.sheetnames[:2] == [DOCUMENTS_SHEET, LINES_SHEET]
    assert len(wb.sheetnames) == 3
    docs = wb[DOCUMENTS_SHEET]
    assert docs.freeze_panes == "A2"
    assert docs.auto_filter.ref
    assert docs.sheet_view.rightToLeft
    assert docs["A1"].value.endswith("Document ID")
    assert store.ensure_workbook() is False  # idempotent


def test_append_is_cumulative_and_typed(store: ExcelStore) -> None:
    store.append_document(*rows_for("inv_sharon_2026_09", "DOC-000001"))
    store.append_document(*rows_for("inv_galil_2026_10", "DOC-000002"))
    snapshot = store.snapshot()
    assert [d["document_id"] for d in snapshot.documents] == ["DOC-000001", "DOC-000002"]
    first = snapshot.documents[0]
    assert first["total_amount"] == Decimal("3823.2")
    assert first["document_date"] == date(2026, 9, 14)
    assert first["document_type"] == "invoice"
    wb = load_workbook(store.path)
    cell = wb[DOCUMENTS_SHEET]["R2"]
    assert isinstance(cell.value, (int, float)) and cell.number_format == "#,##0.00"
    assert wb[DOCUMENTS_SHEET]["H2"].is_date


def test_document_line_relationship(store: ExcelStore) -> None:
    store.append_document(*rows_for("inv_sharon_2026_09", "DOC-000001"))
    store.append_document(*rows_for("dn_galil_2026_10", "DOC-000002"))
    doc, lines = store.get_document("DOC-000001")  # type: ignore[misc]
    assert len(lines) == doc["line_count"] == 8
    assert all(line["document_id"] == "DOC-000001" for line in lines)
    dn, dn_lines = store.get_document("DOC-000002")  # type: ignore[misc]
    assert dn["document_type"] == "delivery_note" and dn["total_amount"] is None
    assert all(line["unit_price"] is None for line in dn_lines)


def test_persistence_after_restart(store: ExcelStore) -> None:
    store.append_document(*rows_for("inv_sharon_2026_09", "DOC-000001"))
    reopened = ExcelStore(store.path)
    reopened.ensure_workbook()
    assert [d["document_id"] for d in reopened.snapshot().documents] == ["DOC-000001"]
    reopened.append_document(*rows_for("inv_sharon_2026_10", "DOC-000002"))
    assert len(ExcelStore(store.path).snapshot().documents) == 2
    assert store.path.with_suffix(".xlsx.bak").exists()


def test_duplicate_document_id_is_rejected(store: ExcelStore) -> None:
    store.append_document(*rows_for("inv_sharon_2026_09", "DOC-000001"))
    with pytest.raises(ConflictError):
        store.append_document(*rows_for("inv_sharon_2026_09", "DOC-000001"))
    assert len(store.snapshot().documents) == 1


def test_business_duplicate_lookup(store: ExcelStore) -> None:
    store.append_document(*rows_for("inv_sharon_2026_09", "DOC-000001"))
    from app.services.validation.duplicates import business_keys

    keys = business_keys(
        supplier_tax_id="514789635", supplier_name="whatever", document_type="invoice", document_number="2026-0912"
    )
    assert find_business_duplicate(store.snapshot().documents, keys) == "DOC-000001"


def test_formula_injection_is_neutralised(store: ExcelStore) -> None:
    document, lines = rows_for("inv_sharon_2026_09", "DOC-000001")
    document["supplier_name"] = '=HYPERLINK("http://evil.example","click")'
    document["validation_notes"] = "@SUM(1+1)"
    store.append_document(document, lines)
    wb = load_workbook(store.path)
    cell = wb[DOCUMENTS_SHEET]["C2"]
    assert cell.data_type == "s"  # stored as text, never as a formula
    assert cell.value == '=HYPERLINK("http://evil.example","click")'
    assert store.snapshot().documents[0]["supplier_name"].startswith("=HYPERLINK")


def test_reader_tolerates_reordered_and_extra_columns(store: ExcelStore) -> None:
    store.append_document(*rows_for("inv_sharon_2026_09", "DOC-000001"))
    wb = load_workbook(store.path)
    ws = wb[DOCUMENTS_SHEET]
    ws.insert_cols(1)
    ws["A1"] = "הערות שלי\nMy notes"
    ws["A2"] = "checked"
    wb.save(store.path)
    snapshot = ExcelStore(store.path).snapshot()
    assert snapshot.documents[0]["document_id"] == "DOC-000001"
    # Appending after a manual edit keeps the user's column intact.
    reopened = ExcelStore(store.path)
    reopened.append_document(*rows_for("inv_sharon_2026_10", "DOC-000002"))
    assert load_workbook(store.path)[DOCUMENTS_SHEET]["A2"].value == "checked"


def test_missing_column_or_corrupt_workbook_errors(tmp_path: Path, store: ExcelStore) -> None:
    wb = load_workbook(store.path)
    wb[DOCUMENTS_SHEET]["C1"] = "renamed"
    wb.save(store.path)
    with pytest.raises(ExcelStoreError) as exc:
        ExcelStore(store.path).snapshot()
    assert "Supplier" in exc.value.message
    corrupt = tmp_path / "corrupt.xlsx"
    corrupt.write_bytes(b"not a zip file")
    with pytest.raises(ExcelStoreError) as exc:
        ExcelStore(corrupt).snapshot()
    assert exc.value.code == "workbook_unreadable"


def test_removing_documents_deletes_their_rows_and_keeps_the_rest_in_order(store: ExcelStore) -> None:
    cases = [
        ("inv_sharon_2026_09", "DOC-000001"),
        ("inv_galil_2026_10", "DOC-000002"),
        ("dn_galil_2026_10", "DOC-000003"),
    ]
    for case_id, document_id in cases:
        store.append_document(*rows_for(case_id, document_id))

    assert store.remove_documents({"DOC-000002"}) == 1

    snapshot = store.snapshot()
    assert [d["document_id"] for d in snapshot.documents] == ["DOC-000001", "DOC-000003"]
    assert {line["document_id"] for line in snapshot.lines} == {"DOC-000001", "DOC-000003"}
    expected_lines = len(load_expected("inv_sharon_2026_09")["line_items"]) + len(
        load_expected("dn_galil_2026_10")["line_items"]
    )
    assert len(snapshot.lines) == expected_lines
    assert store.path.with_suffix(".xlsx.bak").exists()
    # Unknown IDs write nothing.
    before = store.path.read_bytes()
    assert store.remove_documents({"DOC-999999"}) == 0
    assert store.path.read_bytes() == before
