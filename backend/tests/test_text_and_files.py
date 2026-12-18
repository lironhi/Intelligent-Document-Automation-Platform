from __future__ import annotations

import io
from datetime import date
from decimal import Decimal

import pymupdf
import pytest
from PIL import Image

from app.core.errors import InvalidDocumentError, PayloadTooLargeError, UnsupportedFileError
from app.core.text import (
    hebrew_reversal_score,
    is_valid_israeli_tax_id,
    normalize_company_name,
    normalize_currency,
    normalize_unit,
    parse_date,
    parse_decimal,
    safe_filename,
)
from app.services.documents.files import detect_file
from app.services.documents.preprocess import prepare_document
from tests.conftest import DOCUMENTS


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1,234.50", Decimal("1234.50")),
        ("₪ 1,234.50", Decimal("1234.50")),
        ('1234.5 ש"ח', Decimal("1234.5")),
        ("50.00-", Decimal("-50.00")),
        ("(12.30)", Decimal("-12.30")),
        ("1.234,56", Decimal("1234.56")),
        ("18%", Decimal("18")),
        (7, Decimal("7")),
        (None, None),
        ("null", None),
    ],
)
def test_parse_decimal(raw: object, expected: Decimal | None) -> None:
    assert parse_decimal(raw) == expected


@pytest.mark.parametrize("raw", ["abc", "12.3.4", "1,2,3a"])
def test_parse_decimal_rejects_garbage(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_decimal(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-11-05", date(2026, 11, 5)),
        ("05/11/2026", date(2026, 11, 5)),  # Israeli day-first
        ("5.11.26", date(2026, 11, 5)),
        ("05-11-2026", date(2026, 11, 5)),
        (None, None),
    ],
)
def test_parse_date_day_first(raw: str | None, expected: date | None) -> None:
    assert parse_date(raw) == expected


def test_units_currency_names_and_tax_ids() -> None:
    assert normalize_unit('ק"ג') == normalize_unit("קג") == normalize_unit("kg") == "kg"
    assert normalize_unit("יח'") == normalize_unit("יחידה") == "unit"
    assert normalize_currency("₪") == normalize_currency('ש"ח') == "ILS"
    assert (
        normalize_company_name('ירקות השרון בע"מ')
        == normalize_company_name("ירקות השרון בע״מ ")
        == normalize_company_name("ירקות השרון")
    )
    assert is_valid_israeli_tax_id("514789635")
    assert not is_valid_israeli_tax_id("514789636")
    assert not is_valid_israeli_tax_id("")


def test_reversed_hebrew_detection() -> None:
    logical = "חשבונית מס עבור לקוחות במטבח המרכזי ירקות ופירות מן השוק"
    visual = " ".join(word[::-1] for word in logical.split())
    assert hebrew_reversal_score(logical) < 0.2
    assert hebrew_reversal_score(visual) > 0.8


def test_safe_filename_strips_paths_and_controls() -> None:
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("..\\..\\חשבונית\x00.pdf") == "חשבונית.pdf"
    assert safe_filename("") == "attachment"
    assert "/" not in safe_filename("a/b/c<script>.pdf")


# --- File detection -------------------------------------------------------------------------


def test_detects_by_content_and_warns_on_mismatched_extension() -> None:
    pdf = (DOCUMENTS / "inv_sharon_2026_09.pdf").read_bytes()
    detected = detect_file(pdf, "invoice.png", 10_000_000)
    assert detected.media_type == "application/pdf"
    assert detected.warnings


@pytest.mark.parametrize(
    ("content", "name", "error"),
    [
        (b"", "a.pdf", UnsupportedFileError),
        (b"PK\x03\x04 zip", "price.xlsx", UnsupportedFileError),
        (b"%PDF-1.7 ...", "evil.exe", UnsupportedFileError),
        (b"MZ\x90\x00", "invoice.pdf", UnsupportedFileError),
        (b"%PDF-" + b"0" * 200, "big.pdf", PayloadTooLargeError),
    ],
)
def test_rejects_invalid_files(content: bytes, name: str, error: type[Exception]) -> None:
    with pytest.raises(error):
        detect_file(content, name, max_bytes=100)


# --- Preprocessing --------------------------------------------------------------------------


def test_digital_pdf_uses_text_layer_and_images() -> None:
    prepared = prepare_document(
        (DOCUMENTS / "inv_sharon_2026_09.pdf").read_bytes(), "application/pdf", max_pages=6, max_edge_px=1000
    )
    assert prepared.input_strategy == "text_and_images"
    assert prepared.text_quality.reliable and prepared.text_quality.contains_hebrew
    assert "עגבניות" in (prepared.text_layer or "")
    assert len(prepared.images) == 1 and max(Image.open(io.BytesIO(prepared.images[0].data)).size) <= 1000


def test_scanned_pdf_falls_back_to_images_only() -> None:
    prepared = prepare_document(
        (DOCUMENTS / "inv_sharon_2026_11_scan.pdf").read_bytes(), "application/pdf", max_pages=6, max_edge_px=1000
    )
    assert prepared.input_strategy == "images_only"
    assert prepared.text_layer is None
    assert not prepared.text_quality.available


def test_multi_page_pdf_and_page_limit() -> None:
    content = (DOCUMENTS / "inv_bakery_2026_11.pdf").read_bytes()
    assert prepare_document(content, "application/pdf", max_pages=6, max_edge_px=800).page_count == 2
    with pytest.raises(InvalidDocumentError) as exc:
        prepare_document(content, "application/pdf", max_pages=1, max_edge_px=800)
    assert exc.value.code == "pdf_too_many_pages"


def test_encrypted_and_corrupt_pdfs_fail_with_clear_codes() -> None:
    doc = pymupdf.open()
    doc.new_page()
    encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    with pytest.raises(InvalidDocumentError) as exc:
        prepare_document(encrypted, "application/pdf", max_pages=6, max_edge_px=800)
    assert exc.value.code == "pdf_encrypted"
    with pytest.raises(InvalidDocumentError) as exc:
        prepare_document(b"%PDF-1.7\n" + b"\x00garbage" * 50, "application/pdf", max_pages=6, max_edge_px=800)
    assert exc.value.code == "pdf_unreadable"


def test_images_are_normalised_and_reencoded() -> None:
    prepared = prepare_document(
        (DOCUMENTS / "dn_golan_2026_11_photo.png").read_bytes(), "image/png", max_pages=6, max_edge_px=900
    )
    assert prepared.kind == "image" and prepared.input_strategy == "images_only"
    image = prepared.images[0]
    assert image.media_type == "image/jpeg"
    assert max(Image.open(io.BytesIO(image.data)).size) <= 900
    with pytest.raises(InvalidDocumentError):
        prepare_document(b"\x89PNG\r\n\x1a\nbroken", "image/png", max_pages=6, max_edge_px=900)
