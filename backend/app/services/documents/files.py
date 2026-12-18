"""File type detection and upload validation. Content (magic bytes) is authoritative, not the name."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from app.core.errors import PayloadTooLargeError, UnsupportedFileError
from app.core.text import safe_filename

SUPPORTED_MEDIA_TYPES = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}
ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
# Extensions we never accept even if the bytes look like a supported type (e.g. polyglot files).
BLOCKED_EXTENSIONS = {"exe", "js", "html", "htm", "svg", "bat", "cmd", "sh", "ps1", "vbs", "jar", "msi", "scr"}


@dataclass(frozen=True)
class DetectedFile:
    media_type: str
    extension: str
    safe_name: str
    sha256: str
    size: int
    warnings: list[str] = field(default_factory=list)


def sniff_media_type(content: bytes) -> str | None:
    head = content[:1024]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if b"%PDF-" in head:
        return "application/pdf"
    return None


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _extension(name: str) -> str:
    _, dot, ext = name.rpartition(".")
    return ext.lower() if dot else ""


def detect_file(content: bytes, filename: str | None, max_bytes: int) -> DetectedFile:
    """Validate size, extension and content type. Raises on anything we will not process."""
    name = safe_filename(filename, fallback="document")
    if not content:
        raise UnsupportedFileError("The file is empty.", code="empty_file")
    if len(content) > max_bytes:
        raise PayloadTooLargeError(
            f"The file is {len(content) / 1_048_576:.1f} MB; the limit is {max_bytes / 1_048_576:.0f} MB.",
            code="file_too_large",
        )
    ext = _extension(name)
    if ext in BLOCKED_EXTENSIONS:
        raise UnsupportedFileError(f"Files of type .{ext} are not accepted.", code="blocked_extension")
    media_type = sniff_media_type(content)
    if media_type is None:
        raise UnsupportedFileError(
            "Only PDF, PNG and JPEG documents are supported (the file content is a different format).",
            code="unsupported_content",
        )
    warnings: list[str] = []
    expected_ext = SUPPORTED_MEDIA_TYPES[media_type]
    if ext and ext not in ALLOWED_EXTENSIONS:
        raise UnsupportedFileError(f"Files with extension .{ext} are not accepted.", code="unsupported_extension")
    if ext and {ext, expected_ext} != {"jpeg", "jpg"} and ext != expected_ext:
        warnings.append(f"File extension .{ext} does not match its content ({media_type}); content was used.")
    return DetectedFile(
        media_type=media_type,
        extension=expected_ext,
        safe_name=name,
        sha256=sha256_hex(content),
        size=len(content),
        warnings=warnings,
    )
