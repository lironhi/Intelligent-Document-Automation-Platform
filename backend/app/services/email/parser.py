"""RFC 822 / MIME parsing with the standard library (RFC 2047 / 2231 Hebrew headers and filenames)."""

from __future__ import annotations

import email
import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email import policy
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser

from app.core.errors import MalformedEmailError
from app.core.text import clean_text

MAX_BODY_CHARS = 20_000


@dataclass
class ParsedAttachment:
    filename: str | None
    content_type: str
    payload: bytes
    disposition: str | None
    content_id: str | None
    is_inline_image: bool


@dataclass
class ParsedEmail:
    message_id: str | None
    sender: str | None
    recipients: str | None
    subject: str | None
    sent_at: datetime | None
    text_body: str | None
    html_body: str | None
    attachments: list[ParsedAttachment]
    raw_sha256: str
    raw_size: int
    defects: list[str] = field(default_factory=list)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "head"}:
            self._skip += 1
        elif tag in {"br", "p", "div", "tr", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "head"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    text = "".join(parser.parts)
    lines = [clean_text(line) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


_FOLDING = re.compile(r"\r?\n[ \t]+")


def _undo_8bit_escape(value: str) -> str:
    """Headers with raw (undeclared) UTF-8 bytes arrive as surrogate escapes; decode them as UTF-8."""
    try:
        return value.encode("ascii", "surrogateescape").decode("utf-8", "replace")
    except UnicodeEncodeError:
        return value


def _header(msg: EmailMessage, name: str) -> str | None:
    """Decoded header value.

    Mail clients split long Hebrew display names into several RFC 2047 encoded-words, often mid-word
    and sometimes mid-character. RFC 2047 says the whitespace between adjacent encoded-words is
    ignored, but the default policy keeps it inside address headers ("השרו ן"). email.header joins
    adjacent encoded-words before decoding, so the raw value is decoded with it; the policy's lenient
    parser remains the fallback for malformed encodings.
    """
    raw = next((value for key, value in msg.raw_items() if key.lower() == name.lower()), None)
    if raw is None:
        return None
    try:
        return clean_text(str(make_header(decode_header(_undo_8bit_escape(_FOLDING.sub(" ", raw))))))
    except Exception:
        try:
            value = msg.get(name)
        except Exception:  # malformed header encodings
            return None
        return clean_text(str(value)) if value is not None else None


def _decode_part_text(part: EmailMessage) -> str | None:
    try:
        content = part.get_content()
        return content if isinstance(content, str) else None
    except Exception:
        payload = part.get_payload(decode=True)
        if isinstance(payload, bytes):
            return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        return None


def parse_email(raw: bytes) -> ParsedEmail:
    if not raw or not raw.strip():
        raise MalformedEmailError("The email payload is empty.")
    try:
        msg = email.message_from_bytes(raw, policy=policy.default)
    except Exception as exc:  # pragma: no cover - the stdlib parser is very lenient
        raise MalformedEmailError("The payload could not be parsed as an email message.") from exc
    assert isinstance(msg, EmailMessage)
    present = [h for h in ("From", "To", "Subject", "Message-ID", "Date") if msg.get(h) is not None]
    if len(present) < 2 or msg.get("From") is None:
        raise MalformedEmailError(
            "This does not look like an RFC 822 email (missing From and other standard headers). "
            "Upload a .eml file exported from the mail client."
        )

    sent_at = None
    date_header = msg.get("Date")
    if date_header is not None:
        try:
            parsed = parsedate_to_datetime(str(date_header))
            sent_at = parsed.astimezone(UTC).replace(tzinfo=None) if parsed.tzinfo else parsed
        except (TypeError, ValueError):
            sent_at = None

    text_part = msg.get_body(preferencelist=("plain",))
    html_part = msg.get_body(preferencelist=("html",))
    text_body = _decode_part_text(text_part) if text_part is not None else None
    html_body = _decode_part_text(html_part) if html_part is not None else None
    if not text_body and html_body:
        text_body = html_to_text(html_body)
    referenced_cids = set(re.findall(r"cid:([^\"'>\s]+)", html_body or "", flags=re.IGNORECASE))

    attachments: list[ParsedAttachment] = []
    for part in msg.walk():
        if part.is_multipart() or part is text_part or part is html_part:
            continue
        content_type = part.get_content_type()
        filename = part.get_filename()
        disposition = part.get_content_disposition()
        if filename is None and disposition is None and content_type.startswith("text/"):
            continue  # alternative body parts we did not select
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            payload = b""
        content_id = (part.get("Content-ID") or "").strip().strip("<>") or None
        is_inline_image = content_type.startswith("image/") and (
            (content_id is not None and content_id in referenced_cids) or (disposition == "inline" and filename is None)
        )
        attachments.append(
            ParsedAttachment(
                filename=clean_text(filename) if filename else None,
                content_type=content_type,
                payload=payload,
                disposition=disposition,
                content_id=content_id,
                is_inline_image=is_inline_image,
            )
        )

    recipients_header = msg.get_all("To", []) + msg.get_all("Cc", [])
    recipients = ", ".join(addr for _, addr in getaddresses([str(h) for h in recipients_header]) if addr) or None
    return ParsedEmail(
        message_id=_header(msg, "Message-ID"),
        sender=_header(msg, "From"),
        recipients=recipients,
        subject=_header(msg, "Subject"),
        sent_at=sent_at,
        text_body=(text_body or "")[:MAX_BODY_CHARS] or None,
        html_body=html_body,
        attachments=attachments,
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        raw_size=len(raw),
        defects=[type(d).__name__ for d in msg.defects],
    )
