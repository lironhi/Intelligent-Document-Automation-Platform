"""Turn a validated file into model inputs: page images and (when trustworthy) the PDF text layer."""

from __future__ import annotations

import io
import logging
import threading
from dataclasses import dataclass, field

import pymupdf
from PIL import Image, ImageOps

from app.core.errors import InvalidDocumentError
from app.core.text import clean_text, contains_hebrew, hebrew_reversal_score
from app.services.extraction.providers.base import ImageInput

logger = logging.getLogger(__name__)

MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard
MAX_ENCODED_IMAGE_BYTES = 3_500_000  # stay well under provider per-image limits
MIN_CHARS_PER_PAGE = 40

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

# PyMuPDF is not thread-safe. Rendering takes milliseconds, so PDF work is serialised process-wide while the
# slow part (the AI call) still runs concurrently for regression runs and the Playground.
_PYMUPDF_LOCK = threading.Lock()


@dataclass
class TextLayerQuality:
    available: bool
    reliable: bool
    characters: int
    contains_hebrew: bool
    reversal_score: float
    reason: str


@dataclass
class PreparedDocument:
    kind: str  # pdf | image
    page_count: int
    images: list[ImageInput]
    text_layer: str | None
    text_quality: TextLayerQuality
    input_strategy: str  # text_and_images | images_only
    warnings: list[str] = field(default_factory=list)


def _encode_pixmap(pix: pymupdf.Pixmap) -> tuple[str, bytes]:
    data = pix.tobytes("png")
    if len(data) <= MAX_ENCODED_IMAGE_BYTES:
        return "image/png", data
    return "image/jpeg", pix.tobytes("jpeg", jpg_quality=85)


def assess_text_layer(pages_text: list[str]) -> TextLayerQuality:
    joined = "\n".join(pages_text)
    meaningful = sum(1 for ch in joined if ch.isalnum())
    hebrew = contains_hebrew(joined)
    reversal = hebrew_reversal_score(joined) if hebrew else 0.0
    if meaningful == 0:
        return TextLayerQuality(False, False, 0, False, 0.0, "no text layer (scanned or image-only PDF)")
    replacement_ratio = joined.count("�") / max(len(joined), 1)
    thin_pages = sum(1 for text in pages_text if sum(ch.isalnum() for ch in text) < MIN_CHARS_PER_PAGE)
    if replacement_ratio > 0.02:
        return TextLayerQuality(True, False, meaningful, hebrew, reversal, "text layer has unmapped glyphs")
    if hebrew and reversal > 0.5:
        return TextLayerQuality(
            True, False, meaningful, hebrew, reversal, "Hebrew text stored in visual (reversed) order"
        )
    if thin_pages:
        return TextLayerQuality(True, False, meaningful, hebrew, reversal, f"{thin_pages} page(s) have almost no text")
    return TextLayerQuality(True, True, meaningful, hebrew, reversal, "text layer looks reliable")


def prepare_pdf(content: bytes, *, max_pages: int, max_edge_px: int) -> PreparedDocument:
    with _PYMUPDF_LOCK:
        return _prepare_pdf(content, max_pages=max_pages, max_edge_px=max_edge_px)


def _prepare_pdf(content: bytes, *, max_pages: int, max_edge_px: int) -> PreparedDocument:
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several exception types for damaged files
        raise InvalidDocumentError(
            "The PDF file is damaged or unreadable. Ask the supplier to resend it.", code="pdf_unreadable"
        ) from exc
    with doc:
        if doc.needs_pass or doc.is_encrypted:
            raise InvalidDocumentError(
                "The PDF is password-protected. Ask the supplier for an unprotected copy.", code="pdf_encrypted"
            )
        if doc.page_count == 0:
            raise InvalidDocumentError("The PDF has no pages.", code="pdf_empty")
        if doc.page_count > max_pages:
            raise InvalidDocumentError(
                f"The PDF has {doc.page_count} pages; the configured limit is {max_pages} (MAX_PDF_PAGES).",
                code="pdf_too_many_pages",
            )
        pages_text: list[str] = []
        images: list[ImageInput] = []
        try:
            for index, page in enumerate(doc, start=1):
                pages_text.append(page.get_text("text") or "")
                zoom = max_edge_px / max(page.rect.width, page.rect.height)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                media_type, data = _encode_pixmap(pix)
                images.append(ImageInput(media_type=media_type, data=data, page_number=index))
        except Exception as exc:
            raise InvalidDocumentError(
                "A page of the PDF could not be rendered. The file may be damaged.", code="pdf_render_failed"
            ) from exc
    quality = assess_text_layer(pages_text)
    warnings: list[str] = []
    text_layer = None
    if quality.reliable:
        text_layer = "\n".join(
            f"--- page {i} ---\n{clean_text(t.replace(chr(10), ' | ')) or ''}" for i, t in enumerate(pages_text, 1)
        )
        strategy = "text_and_images"
    else:
        strategy = "images_only"
        if quality.available:
            warnings.append(f"PDF text layer ignored: {quality.reason}.")
    return PreparedDocument(
        kind="pdf",
        page_count=len(images),
        images=images,
        text_layer=text_layer,
        text_quality=quality,
        input_strategy=strategy,
        warnings=warnings,
    )


def prepare_image(content: bytes, *, max_edge_px: int) -> PreparedDocument:
    try:
        with Image.open(io.BytesIO(content)) as img:
            img.load()
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            if max(img.size) > max_edge_px:
                img.thumbnail((max_edge_px, max_edge_px), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            # Re-encoding strips metadata and neutralises malformed payloads.
            img.save(buffer, format="JPEG", quality=90, optimize=True)
    except Image.DecompressionBombError as exc:
        raise InvalidDocumentError("The image is too large to process safely.", code="image_too_large") from exc
    except Exception as exc:
        raise InvalidDocumentError("The image file is damaged or unreadable.", code="image_unreadable") from exc
    quality = TextLayerQuality(False, False, 0, False, 0.0, "image document (no text layer)")
    return PreparedDocument(
        kind="image",
        page_count=1,
        images=[ImageInput(media_type="image/jpeg", data=buffer.getvalue(), page_number=1)],
        text_layer=None,
        text_quality=quality,
        input_strategy="images_only",
    )


def prepare_document(content: bytes, media_type: str, *, max_pages: int, max_edge_px: int) -> PreparedDocument:
    if media_type == "application/pdf":
        return prepare_pdf(content, max_pages=max_pages, max_edge_px=max_edge_px)
    return prepare_image(content, max_edge_px=max_edge_px)
