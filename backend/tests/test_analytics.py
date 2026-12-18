from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook

from app.services.analytics.export import build_extract, extract_filename
from app.services.analytics.service import AnalyticsFilters, AnalyticsService, file_kind, product_key
from app.services.excel.ledger import LedgerContext, build_ledger_rows
from app.services.excel.workbook import ExcelStore
from app.services.extraction.schema import parse_extraction
from tests.conftest import load_expected


def add(store: ExcelStore, case_id: str, document_id: str, filename: str | None = None) -> None:
    doc = parse_extraction(load_expected(case_id))
    ctx = LedgerContext(document_id, filename or f"{case_id}.pdf", None, None, "v1", "simulated (demo)", "אוטומטי")
    store.append_document(*build_ledger_rows(doc, [], ctx))


@pytest.fixture
def analytics(tmp_path: Path) -> AnalyticsService:
    store = ExcelStore(tmp_path / "ledger.xlsx")
    store.ensure_workbook()
    for i, case in enumerate(
        ["inv_sharon_2026_09", "inv_sharon_2026_10", "inv_galil_2026_10", "dn_galil_2026_10", "inv_sharon_2026_12"], 1
    ):
        add(store, case, f"DOC-{i:06d}")
    return AnalyticsService(store)


def test_spending_uses_invoices_only_no_double_counting(analytics: AnalyticsService) -> None:
    expected_total = sum(
        float(load_expected(c)["total_amount"])
        for c in ["inv_sharon_2026_09", "inv_sharon_2026_10", "inv_galil_2026_10", "inv_sharon_2026_12"]
    )
    summary = analytics.summary(AnalyticsFilters(), needs_review=0)
    assert summary["total_spend"] == pytest.approx(expected_total, abs=0.01)
    assert summary["invoices"] == 4 and summary["delivery_notes"] == 1
    # The delivery note of the dairy order adds no spending:
    galil = next(r for r in analytics.by_supplier(AnalyticsFilters()) if "גליל" in r["supplier"])
    assert galil["total"] == pytest.approx(float(load_expected("inv_galil_2026_10")["total_amount"]))
    assert galil["invoices"] == 1 and galil["delivery_notes"] == 1


def test_grouping_by_site_and_month(analytics: AnalyticsService) -> None:
    sites = {r["site"]: r for r in analytics.by_site(AnalyticsFilters())}
    assert set(sites) == {"המטבח המרכזי - לוד", "קמפוס נובה-טק, הרצליה פיתוח", "מגדל אורבן-דאטה, תל אביב"}
    months = {m["month"]: m for m in analytics.monthly(AnalyticsFilters())}
    assert months["2026-10"]["invoices"] == 2 and months["2026-10"]["delivery_notes"] == 1
    assert months["2026-09"]["spend"] == pytest.approx(float(load_expected("inv_sharon_2026_09")["total_amount"]))


def test_filters(analytics: AnalyticsService) -> None:
    october = AnalyticsFilters(date_from=date(2026, 10, 1), date_to=date(2026, 10, 31))
    assert analytics.summary(october, needs_review=0)["invoices"] == 2
    supplier = next(o["key"] for o in analytics.filter_options()["suppliers"] if "השרון" in o["label"])
    assert analytics.summary(AnalyticsFilters(supplier=supplier), needs_review=0)["invoices"] == 3
    assert analytics.summary(AnalyticsFilters(document_type="delivery_note"), needs_review=0)["total_spend"] == 0


def test_price_trend_series_and_unit_separation(analytics: AnalyticsService) -> None:
    products = analytics.products(AnalyticsFilters())
    tomatoes = next(p for p in products if p["product_name"] == "עגבניות")
    assert tomatoes["points"] == 3 and tomatoes["unit"] == 'ק"ג'
    trend = analytics.price_trend(AnalyticsFilters(), tomatoes["key"])
    assert [p["unit_price"] for p in trend["points"]] == [6.9, 7.4, 7.8]
    assert trend["change_ratio"] == pytest.approx((7.8 - 6.9) / 6.9, abs=1e-4)
    # Same product in a different unit or currency is a different series.
    assert product_key({"product_name": "עגבניות", "unit_of_measure": "ארגז"}, "ILS") != tomatoes["key"]
    assert product_key({"product_name": "עגבניות", "unit_of_measure": 'ק"ג'}, "USD") != tomatoes["key"]


def test_delivery_note_analytics_are_separate(analytics: AnalyticsService) -> None:
    notes = analytics.delivery_notes(AnalyticsFilters())
    assert notes["count"] == 1
    assert notes["top_products"][0]["quantity"] > 0


def test_file_type_filter_uses_the_format_of_the_source_attachment(tmp_path: Path) -> None:
    store = ExcelStore(tmp_path / "ledger.xlsx")
    store.ensure_workbook()
    add(store, "inv_sharon_2026_09", "DOC-000001")
    add(store, "inv_sharon_2026_10", "DOC-000002", filename="צילום חשבונית.JPG")
    analytics = AnalyticsService(store)
    assert analytics.summary(AnalyticsFilters(file_type="pdf"), needs_review=0)["documents"] == 1
    assert analytics.summary(AnalyticsFilters(file_type="image"), needs_review=0)["documents"] == 1
    assert [r["total"] for r in analytics.by_supplier(AnalyticsFilters(file_type="image"))] == [
        pytest.approx(float(load_expected("inv_sharon_2026_10")["total_amount"]))
    ]
    assert file_kind({"source_filename": "scan.jpeg"}) == "image"
    assert file_kind({"source_filename": "notes"}) is None and file_kind({}) is None


def test_filtered_extract_holds_only_the_matching_rows(analytics: AnalyticsService, tmp_path: Path) -> None:
    ledger = analytics.excel.path
    ledger_before = ledger.read_bytes()
    october = AnalyticsFilters(date_from=date(2026, 10, 1), date_to=date(2026, 10, 31))

    extract = build_extract(analytics.excel, analytics, october)

    assert ledger.read_bytes() == ledger_before  # the cumulative workbook is not touched
    assert extract.filename == "financial_documents_2026-10-01_to_2026-10-31.xlsx"
    assert extract.documents == 3
    # Same layout as the ledger: the ledger reader reads the extract back.
    copy = tmp_path / "extract.xlsx"
    copy.write_bytes(extract.content)
    snapshot = ExcelStore(copy).snapshot()
    assert [d["document_id"] for d in snapshot.documents] == ["DOC-000002", "DOC-000003", "DOC-000004"]
    assert {d["document_type"] for d in snapshot.documents} == {"invoice", "delivery_note"}
    expected_lines = sum(
        len(load_expected(c)["line_items"]) for c in ["inv_sharon_2026_10", "inv_galil_2026_10", "dn_galil_2026_10"]
    )
    assert len(snapshot.lines) == expected_lines
    assert {line["document_id"] for line in snapshot.lines} == {"DOC-000002", "DOC-000003", "DOC-000004"}

    workbook = load_workbook(io.BytesIO(extract.content))
    assert workbook.sheetnames == ["Summary", "Documents", "DocumentLines"]
    summary = {row[0]: row[1] for row in workbook["Summary"].iter_rows(values_only=True) if row[0]}
    assert summary["תקופה (לפי תאריך המסמך)"] == "01/10/2026 – 31/10/2026"
    assert summary["מסמכים"] == 3 and summary["חשבוניות"] == 2 and summary["תעודות משלוח"] == 1
    october_spend = sum(float(load_expected(c)["total_amount"]) for c in ["inv_sharon_2026_10", "inv_galil_2026_10"])
    assert summary['סה"כ הוצאות בש"ח (חשבוניות, כולל מע"מ)'] == pytest.approx(october_spend)


def test_extract_with_no_match_is_an_empty_workbook(analytics: AnalyticsService) -> None:
    extract = build_extract(analytics.excel, analytics, AnalyticsFilters(date_from=date(2030, 1, 1)))
    workbook = load_workbook(io.BytesIO(extract.content))
    assert extract.documents == 0 and workbook["Documents"].max_row == 1


def test_extract_filename_describes_the_filters() -> None:
    assert extract_filename(AnalyticsFilters()) == "financial_documents_all.xlsx"
    assert extract_filename(AnalyticsFilters(document_type="invoice", file_type="image")) == (
        "financial_documents_invoices_images.xlsx"
    )
    assert extract_filename(AnalyticsFilters(date_from=date(2026, 12, 1), supplier="tax:123456789")) == (
        "financial_documents_from_2026-12-01_filtered.xlsx"
    )
