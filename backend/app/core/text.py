"""Text, number and date normalisation helpers with Hebrew / Israeli conventions.

Used by extraction parsing, validation, evaluation and analytics so that every component
normalises values the same way.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# Bidi control characters frequently embedded in Hebrew PDFs / emails.
_BIDI_CONTROLS = dict.fromkeys(map(ord, "‎‏‪‫‬‭‮⁦⁧⁨⁩؜﻿"))
_NIQQUD_RE = re.compile(r"[֑-ׇ]")
_WS_RE = re.compile(r"\s+")
_HEBREW_RE = re.compile(r"[א-ת]")
_FINAL_LETTERS = set("ךםןףץ")
_NON_FINAL_OF_FINAL = set("כמנפצ")

_QUOTE_MAP = str.maketrans(
    {
        "׳": "'",  # Hebrew geresh
        "״": '"',  # Hebrew gershayim
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "´": "'",
        "`": "'",
    }
)

_LEGAL_SUFFIXES = [
    'בע"מ',
    "בעמ",
    "בע''מ",
    "ltd.",
    "ltd",
    "limited",
    "inc.",
    "inc",
    'ע"ר',
]


def clean_text(value: str | None) -> str | None:
    """Remove control/bidi characters, unify quotes and collapse whitespace. Returns None for empty."""
    if value is None:
        return None
    text = unicodedata.normalize("NFC", str(value))
    text = text.translate(_BIDI_CONTROLS).translate(_QUOTE_MAP)
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    text = _WS_RE.sub(" ", text).strip()
    return text or None


def normalize_for_compare(value: str | None) -> str:
    """Aggressive normalisation for equality checks (evaluation, duplicate detection)."""
    text = clean_text(value) or ""
    text = unicodedata.normalize("NFKC", text)
    text = _NIQQUD_RE.sub("", text)
    text = text.lower()
    text = re.sub(r"[\"'.,;:()\[\]{}\-–—_/\\|]", " ", text)
    return _WS_RE.sub(" ", text).strip()


def normalize_company_name(value: str | None) -> str:
    """Normalise a company name and drop legal-form suffixes (בע"מ, Ltd...)."""
    text = clean_text(value) or ""
    lowered = text.lower()
    for suffix in _LEGAL_SUFFIXES:
        lowered = lowered.replace(suffix, " ")
    return normalize_for_compare(lowered)


def normalize_identifier(value: str | None) -> str:
    """Normalise identifiers (document numbers, tax IDs, PO numbers, product codes)."""
    text = clean_text(value) or ""
    text = unicodedata.normalize("NFKC", text).upper()
    return re.sub(r"[^0-9A-Zא-ת]", "", text)


def contains_hebrew(text: str | None) -> bool:
    return bool(text and _HEBREW_RE.search(text))


def hebrew_reversal_score(text: str) -> float:
    """Estimate whether Hebrew text is stored in visual (reversed) order.

    Hebrew final letters (ך ם ן ף ץ) only appear at the end of words. In visually-ordered text
    extracted from some PDFs they appear at the beginning instead. Returns the fraction of
    final-letter occurrences that sit at the *start* of a word (0 = logical order, 1 = reversed).
    """
    at_start = at_end = 0
    for word in re.findall(r"[א-ת]{2,}", text):
        if word[-1] in _FINAL_LETTERS:
            at_end += 1
        if word[0] in _FINAL_LETTERS:
            at_start += 1
    total = at_start + at_end
    return at_start / total if total else 0.0


# --- Numbers -------------------------------------------------------------------------

_CURRENCY_TOKENS = re.compile(r"(₪|ש\"ח|ש''ח|שח|nis|ils|usd|eur|\$|€|£)", re.IGNORECASE)


def parse_decimal(value: object) -> Decimal | None:
    """Parse a monetary/quantity value written in Israeli conventions.

    Handles thousands separators ("1,234.50"), currency symbols, spaces, and trailing minus
    signs ("50.00-"), which are common on Hebrew invoices. Raises ValueError on garbage.
    """
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError("boolean is not a number")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    text = clean_text(str(value))
    if text is None or text.lower() in {"null", "none", "n/a", "-"}:
        return None
    text = _CURRENCY_TOKENS.sub("", text.translate(_QUOTE_MAP)).replace(" ", "").replace(" ", "")
    negative = False
    if text.endswith("-"):
        negative, text = True, text[:-1]
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    if text.startswith("-"):
        negative, text = (not negative), text[1:]
    if text.endswith("%"):
        text = text[:-1]
    if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+", text):  # European style 1.234,50
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", text):
        raise ValueError(f"not a number: {value!r}")
    try:
        number = Decimal(text)
    except InvalidOperation as exc:  # pragma: no cover - guarded by regex
        raise ValueError(f"not a number: {value!r}") from exc
    return -number if negative else number


def money(value: Decimal | None) -> Decimal | None:
    return None if value is None else value.quantize(Decimal("0.01"))


# --- Dates ---------------------------------------------------------------------------

_DATE_PATTERNS = [
    (re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$"), ("y", "m", "d")),
    (re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$"), ("d", "m", "y")),
    (re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{2})$"), ("d", "m", "y2")),
    (re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})$"), ("y", "m", "d")),
]


def parse_date(value: object) -> date | None:
    """Parse a date. Israeli documents are day-first (dd/mm/yyyy); ISO is accepted too."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = clean_text(str(value))
    if not text or text.lower() in {"null", "none"}:
        return None
    text = text.split("T")[0].split(" ")[0]
    for pattern, order in _DATE_PATTERNS:
        match = pattern.match(text)
        if not match:
            continue
        parts = dict(zip(order, match.groups(), strict=True))
        year = int(parts["y"]) if "y" in parts else 2000 + int(parts["y2"])
        return date(year, int(parts["m"]), int(parts["d"]))
    raise ValueError(f"unrecognised date: {value!r}")


# --- Currency & units ------------------------------------------------------------------

_CURRENCY_ALIASES = {
    "₪": "ILS",
    'ש"ח': "ILS",
    "שח": "ILS",
    "שקל": "ILS",
    "שקלים": "ILS",
    "nis": "ILS",
    "ils": "ILS",
    "$": "USD",
    "usd": "USD",
    "דולר": "USD",
    "€": "EUR",
    "eur": "EUR",
    "יורו": "EUR",
}


def normalize_currency(value: str | None) -> str | None:
    text = clean_text(value)
    if not text:
        return None
    key = text.lower().replace("'", '"')
    if key in _CURRENCY_ALIASES:
        return _CURRENCY_ALIASES[key]
    if re.fullmatch(r"[A-Za-z]{3}", text):
        return text.upper()
    raise ValueError(f"unrecognised currency: {value!r}")


_UNIT_ALIASES = {
    "kg": ["kg", "kgs", 'ק"ג', "קג", "קילו", "קילוגרם", "ק''ג"],
    "g": ["g", "gr", "גרם", "גר", "ג'"],
    "unit": ["unit", "units", "pc", "pcs", "יח", "יח'", "יחידה", "יחידות", "יח'.", "ea"],
    "liter": ["l", "lt", "ltr", "liter", "litre", "ליטר", "ל'", "ליטרים"],
    "case": ["case", "box", "ארגז", "ארגזים", "קרטון", "קרטונים"],
    "pack": ["pack", "pkg", "מארז", "מארזים", "חבילה", "חבילות", "אריזה", "אריזות"],
    "tray": ["tray", "מגש", "מגשים", "תבנית", "תבניות"],
    "dozen": ["dozen", "תריסר"],
    "bunch": ["bunch", "צרור", "צרורות"],
}
_UNIT_LOOKUP = {alias.lower(): canonical for canonical, aliases in _UNIT_ALIASES.items() for alias in aliases}


def normalize_unit(value: str | None) -> str | None:
    """Map Hebrew/English unit spellings to a canonical unit; unknown units are kept (normalised)."""
    text = clean_text(value)
    if not text:
        return None
    key = text.lower().rstrip(".")
    if key in _UNIT_LOOKUP:
        return _UNIT_LOOKUP[key]
    key_no_quotes = key.replace('"', "").replace("'", "")
    for alias, canonical in _UNIT_LOOKUP.items():
        if alias.replace('"', "").replace("'", "") == key_no_quotes:
            return canonical
    return normalize_for_compare(text)


# --- Israeli tax identifiers ----------------------------------------------------------


def is_valid_israeli_tax_id(value: str | None) -> bool:
    """Validate an Israeli company number (ח.פ.) / licensed dealer (ע.מ.) / ID check digit."""
    digits = re.sub(r"\D", "", value or "")
    if not digits or len(digits) > 9:
        return False
    digits = digits.zfill(9)
    total = 0
    for index, char in enumerate(digits):
        product = int(char) * (1 if index % 2 == 0 else 2)
        total += product if product < 10 else product - 9
    return total % 10 == 0


# --- Safe filenames ------------------------------------------------------------------

_UNSAFE_FILENAME_CHARS = re.compile(r"[^\w֐-׿.\- ]+", re.UNICODE)


def safe_filename(name: str | None, fallback: str = "attachment") -> str:
    """Return a display-safe filename (no path components, no control chars, bounded length)."""
    text = clean_text(name) or fallback
    text = text.replace("\\", "/").split("/")[-1]
    text = _UNSAFE_FILENAME_CHARS.sub("_", text).strip(" .")
    if not text:
        text = fallback
    stem, dot, ext = text.rpartition(".")
    if dot and len(ext) <= 8:
        return f"{stem[:120]}.{ext}"
    return text[:128]
