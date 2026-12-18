from __future__ import annotations

import base64
from email import policy
from email.headerregistry import Address
from email.message import EmailMessage

import pytest

from app.core.errors import MalformedEmailError
from app.services.email.parser import parse_email
from tests.conftest import EMAILS


def test_parses_hebrew_subject_sender_and_filename() -> None:
    parsed = parse_email((EMAILS / "e01_sharon_sep.eml").read_bytes())
    assert parsed.subject == "חשבונית מס 2026-0912 - ירקות השרון הירוק"
    # The display name is split over two encoded-words in the middle of "השרון"; it must be rejoined.
    assert parsed.sender == "רונית אזולאי - ירקות השרון הירוק בעמ <invoices@sharon-greens.example>"
    assert parsed.message_id and parsed.message_id.startswith("<") and "sharon-greens" in parsed.message_id
    assert parsed.sent_at is not None and parsed.sent_at.year == 2026
    assert parsed.recipients == "invoices@yarzin-sella.example"
    assert "מצורפת חשבונית מס" in (parsed.text_body or "")
    assert parsed.html_body and "<html" in parsed.html_body
    assert len(parsed.attachments) == 1
    attachment = parsed.attachments[0]
    assert attachment.filename == "חשבונית_2026-0912.pdf"
    assert attachment.content_type == "application/pdf"
    assert attachment.payload.startswith(b"%PDF")


def test_every_sample_sender_decodes_without_split_words() -> None:
    senders = {p.name: parse_email(p.read_bytes()).sender or "" for p in sorted(EMAILS.glob("*.eml"))}
    assert senders["e07_oren_with_pricelist.eml"].startswith("שירן לוי - אורן אריזות וחד-פעמי בעמ <")
    # e06 is split in the middle of a two-byte Hebrew letter.
    assert senders["e06_golan_dn_photo.eml"] == "דני פרץ - בשר טרי הגולן בעמ <logistics@golan-meat.example>"
    assert all("  " not in s and "�" not in s for s in senders.values()), senders


SPLIT_NAME = 'ספק בדיקה בע"מ'
_NAME_BYTES = SPLIT_NAME.encode("utf-8")


@pytest.mark.parametrize(
    "from_line",
    [
        # Two encoded-words split at byte 9, i.e. inside a two-byte Hebrew letter.
        b"From: =?utf-8?b?"
        + base64.b64encode(_NAME_BYTES[:9])
        + b"?=\r\n =?utf-8?b?"
        + base64.b64encode(_NAME_BYTES[9:])
        + b"?= <a@b.example>\r\n",
        # Undeclared raw UTF-8 in the header (RFC 6532 style), sent by some clients.
        b"From: " + _NAME_BYTES + b" <a@b.example>\r\n",
    ],
    ids=["split-encoded-words", "raw-utf8"],
)
def test_sender_decoding_edge_cases(from_line: bytes) -> None:
    subject = b"Subject: =?utf-8?b?" + base64.b64encode("חשבונית".encode()) + b"?=\r\n"
    parsed = parse_email(from_line + b"To: x@y.example\r\n" + subject + b"\r\nbody\r\n")
    assert parsed.sender == f"{SPLIT_NAME} <a@b.example>"
    assert parsed.subject == "חשבונית"


def test_multiple_attachments_and_inline_logo_detection() -> None:
    parsed = parse_email((EMAILS / "e03_galil_invoice_and_dn.eml").read_bytes())
    names = [a.filename for a in parsed.attachments]
    assert "חשבונית_88-31045.pdf" in names and "תעודת_משלוח_58231.pdf" in names
    inline = [a for a in parsed.attachments if a.is_inline_image]
    assert len(inline) == 1 and inline[0].content_type == "image/png"
    assert all(not a.is_inline_image for a in parsed.attachments if a.filename and a.filename.endswith(".pdf"))


def test_unsupported_attachment_is_reported() -> None:
    parsed = parse_email((EMAILS / "e07_oren_with_pricelist.eml").read_bytes())
    types = {a.filename: a.content_type for a in parsed.attachments}
    assert types["מחירון_2027.xlsx"].endswith("spreadsheetml.sheet")


def test_plain_text_only_email_and_image_attachment() -> None:
    parsed = parse_email((EMAILS / "e04_yam_photo.eml").read_bytes())
    assert parsed.html_body is None
    assert "צילום" in (parsed.text_body or "")
    assert parsed.attachments[0].content_type == "image/jpeg"


def test_html_only_body_is_converted_to_text() -> None:
    msg = EmailMessage()
    msg["From"] = Address("ספק", addr_spec="a@b.example")
    msg["To"] = "x@y.example"
    msg["Subject"] = "בדיקה"
    msg.set_content("<html><body><p>שלום <b>עולם</b></p><script>alert(1)</script></body></html>", subtype="html")
    parsed = parse_email(msg.as_bytes(policy=policy.SMTP))
    assert parsed.text_body == "שלום עולם"


@pytest.mark.parametrize(
    "payload",
    [b"", b"   ", b"just some random text without headers", b"%PDF-1.7 not an email"],
)
def test_malformed_payloads_are_rejected(payload: bytes) -> None:
    with pytest.raises(MalformedEmailError):
        parse_email(payload)
