"""The Excel workbook is the system of record for committed financial documents.

* Writes are serialised with a process-wide lock and saved atomically (temp file + os.replace), with
  the previous version kept as a ``.bak`` file. One backend process is assumed (documented limitation).
* Columns are located by their English header line, so finance users may reorder columns or add
  their own columns without breaking the reader.
* Text from documents is written as literal strings (never formulas) to prevent formula injection.
"""

from __future__ import annotations

import io
import logging
import os
import re
import shutil
import threading
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.core.errors import ConflictError, ExcelStoreError

logger = logging.getLogger(__name__)

DOCUMENTS_SHEET = "Documents"
LINES_SHEET = "DocumentLines"
ABOUT_SHEET = "About"
EXTRACT_SUMMARY_SHEET = "Summary"

MONEY_FORMAT = "#,##0.00"
PRICE_FORMAT = "#,##0.00##"
QTY_FORMAT = "#,##0.###"
DATE_FORMAT = "dd/mm/yyyy"
DATETIME_FORMAT = "dd/mm/yyyy hh:mm"
RATE_FORMAT = '0.##"%"'

HEADER_FILL = PatternFill("solid", fgColor="1F3A4D")
HEADER_FONT = Font(bold=True, color="FFFFFF")
SECTION_FONT = Font(bold=True, color="1F3A4D")
THIN = Side(style="thin", color="B7C3CC")


@dataclass(frozen=True)
class Column:
    key: str
    he: str
    en: str
    kind: str  # text | money | price | qty | rate | date | datetime | int
    width: float

    @property
    def header(self) -> str:
        return f"{self.he}\n{self.en}"


DOCUMENT_COLUMNS: list[Column] = [
    Column("document_id", "מזהה מסמך", "Document ID", "text", 15),
    Column("document_type", "סוג מסמך", "Document type", "text", 13),
    Column("supplier_name", "ספק", "Supplier", "text", 28),
    Column("supplier_tax_id", "ח.פ. ספק", "Supplier tax ID", "text", 13),
    Column("customer_name", "לקוח", "Customer", "text", 24),
    Column("customer_tax_id", "ח.פ. לקוח", "Customer tax ID", "text", 13),
    Column("document_number", "מספר מסמך", "Document number", "text", 13),
    Column("document_date", "תאריך מסמך", "Document date", "date", 12),
    Column("delivery_date", "תאריך אספקה", "Delivery date", "date", 12),
    Column("target_site", "אתר", "Site", "text", 26),
    Column("target_kitchen", "מטבח", "Kitchen", "text", 16),
    Column("purchase_order_number", "הזמנת רכש", "Purchase order number", "text", 13),
    Column("currency", "מטבע", "Currency", "text", 8),
    Column("subtotal", 'לפני מע"מ', "Subtotal", "money", 12),
    Column("discount", "הנחה", "Discount", "money", 10),
    Column("vat_rate", 'שיעור מע"מ', "VAT rate", "rate", 9),
    Column("vat_amount", 'מע"מ', "VAT amount", "money", 11),
    Column("total_amount", 'סה"כ', "Total", "money", 13),
    Column("line_count", "שורות", "Line count", "int", 8),
    Column("source_filename", "קובץ מקור", "Source filename", "text", 30),
    Column("email_message_id", 'מזהה דוא"ל', "Email message ID", "text", 30),
    Column("email_sender", "שולח", "Email sender", "text", 26),
    Column("processed_at", "תאריך עיבוד", "Processing date", "datetime", 16),
    Column("prompt_version", "גרסת פרומפט", "Prompt version", "text", 22),
    Column("ai_model", "מודל", "AI model", "text", 18),
    Column("approval", "אישור", "Approval", "text", 14),
    Column("validation_notes", "הערות אימות", "Validation notes", "text", 45),
]

LINE_COLUMNS: list[Column] = [
    Column("document_id", "מזהה מסמך", "Document ID", "text", 15),
    Column("line_number", "מס' שורה", "Line number", "int", 8),
    Column("product_name", "מוצר", "Product name", "text", 32),
    Column("product_code", 'מק"ט', "Product code", "text", 12),
    Column("description", "תיאור", "Description", "text", 24),
    Column("quantity", "כמות", "Quantity", "qty", 10),
    Column("unit_of_measure", "יח' מידה", "Unit of measure", "text", 10),
    Column("unit_price", "מחיר יחידה", "Unit price", "price", 11),
    Column("discount", "הנחה", "Discount", "money", 10),
    Column("line_total", 'סה"כ שורה', "Line total", "money", 12),
    Column("vat_rate", 'שיעור מע"מ', "VAT rate", "rate", 9),
]

DOCUMENT_TYPE_LABELS = {"invoice": "חשבונית", "delivery_note": "תעודת משלוח"}
# Value of the "AI model" column for rows produced by DEMO MODE's simulated responses.
SIMULATED_MODEL_LABEL = "simulated (demo)"
_LABEL_TO_TYPE = {v: k for k, v in DOCUMENT_TYPE_LABELS.items()} | {k: k for k in DOCUMENT_TYPE_LABELS}

_FORMATS = {
    "money": MONEY_FORMAT,
    "price": PRICE_FORMAT,
    "qty": QTY_FORMAT,
    "rate": RATE_FORMAT,
    "date": DATE_FORMAT,
    "datetime": DATETIME_FORMAT,
    "int": "0",
}
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass
class LedgerSnapshot:
    documents: list[dict[str, Any]]
    lines: list[dict[str, Any]]
    version: tuple[int, int]


def _safe_text(value: Any) -> str | None:
    if value is None:
        return None
    text = ILLEGAL_CHARACTERS_RE.sub("", str(value)).strip()
    return text or None


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        return None


def _to_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    match = re.match(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})", str(value).strip())
    if match:
        return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


class ExcelStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self._cache: LedgerSnapshot | None = None

    # ------------------------------------------------------------------ creation / checks
    def ensure_workbook(self) -> bool:
        """Create the workbook if missing. Returns True when a new workbook was created."""
        with self._lock:
            if self.path.exists():
                self.verify_structure()
                return False
            self.path.parent.mkdir(parents=True, exist_ok=True)
            workbook = Workbook()
            docs = workbook.active
            docs.title = DOCUMENTS_SHEET
            self._init_sheet(docs, DOCUMENT_COLUMNS)
            lines = workbook.create_sheet(LINES_SHEET)
            self._init_sheet(lines, LINE_COLUMNS)
            self._write_about_sheet(workbook.create_sheet(ABOUT_SHEET))
            self._atomic_save(workbook)
            logger.info("Created workbook %s", self.path.name)
            return True

    @staticmethod
    def _init_sheet(ws: Worksheet, columns: list[Column]) -> None:
        ws.sheet_view.rightToLeft = True
        for idx, column in enumerate(columns, start=1):
            cell = ws.cell(row=1, column=idx, value=column.header)
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = Border(bottom=THIN)
            ws.column_dimensions[get_column_letter(idx)].width = column.width
        ws.row_dimensions[1].height = 34
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}1"

    @staticmethod
    def _write_about_sheet(ws: Worksheet) -> None:
        ws.sheet_view.rightToLeft = True
        ws.column_dimensions["A"].width = 28
        ws.column_dimensions["B"].width = 90
        rows: list[tuple[str, str]] = [
            ("קובץ מסמכים פיננסיים", "Yarzin Sella - Financial documents ledger"),
            ("", ""),
            ("מקור", 'המסמכים נקלטים אוטומטית מדוא"ל ספקים, מחולצים בבינה מלאכותית ומאומתים לפני שמירה.'),
            ("Source", "Rows are appended automatically after AI extraction and deterministic validation."),
            ("גיליון Documents", "שורה אחת לכל חשבונית / תעודת משלוח שאושרה."),
            ("גיליון DocumentLines", "שורות המוצרים של כל מסמך, מקושרות לפי 'מזהה מסמך' (Document ID)."),
            ("חשוב", "אין לשנות את השורה האנגלית בכותרות - המערכת קוראת את העמודות לפיה. מותר להוסיף עמודות."),
            ("Important", "Do not edit the English header line: the system locates columns by it."),
            ("הוצאות", "ניתוחי ההוצאות מבוססים על חשבוניות בלבד; תעודות משלוח אינן נספרות כהוצאה."),
            ("Demo data", "Bundled sample suppliers and documents are fictional demonstration data."),
        ]
        for r, (a, b) in enumerate(rows, start=1):
            ws.cell(row=r, column=1, value=a).font = Font(bold=True)
            ws.cell(row=r, column=2, value=b).alignment = Alignment(wrap_text=True, vertical="top")
        ws["A1"].font = Font(bold=True, size=14)

    def verify_structure(self) -> None:
        workbook = self._load(read_only=True)
        try:
            for sheet, columns in ((DOCUMENTS_SHEET, DOCUMENT_COLUMNS), (LINES_SHEET, LINE_COLUMNS)):
                if sheet not in workbook.sheetnames:
                    raise ExcelStoreError(f"Workbook is missing the '{sheet}' sheet.", code="workbook_structure")
                self._column_index(workbook[sheet], columns)
        finally:
            workbook.close()

    # ------------------------------------------------------------------ low level helpers
    def _load(self, *, read_only: bool) -> Workbook:
        try:
            return load_workbook(self.path, read_only=read_only, data_only=True)
        except FileNotFoundError as exc:
            raise ExcelStoreError("The Excel workbook does not exist yet.", code="workbook_missing") from exc
        except PermissionError as exc:
            raise ExcelStoreError(
                "The Excel workbook is locked by another program. Close it and retry.", code="workbook_locked"
            ) from exc
        except Exception as exc:
            raise ExcelStoreError(
                "The Excel workbook could not be opened (it may be corrupted). Restore it from the .bak copy.",
                code="workbook_unreadable",
            ) from exc

    @staticmethod
    def _column_index(ws: Worksheet, columns: list[Column]) -> dict[str, int]:
        header_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
        by_en: dict[str, int] = {}
        for idx, value in enumerate(header_row):
            if value is None:
                continue
            english = str(value).split("\n")[-1].strip().lower()
            by_en.setdefault(english, idx)
        index: dict[str, int] = {}
        for column in columns:
            position = by_en.get(column.en.lower())
            if position is None:
                raise ExcelStoreError(
                    f"Workbook sheet '{ws.title}' is missing the column '{column.en}'.", code="workbook_structure"
                )
            index[column.key] = position
        return index

    def _atomic_save(self, workbook: Workbook) -> None:
        tmp = self.path.with_name(f".{self.path.stem}.{uuid.uuid4().hex}.tmp.xlsx")
        try:
            workbook.save(tmp)
            if self.path.exists():
                shutil.copy2(self.path, self.path.with_suffix(".xlsx.bak"))
            os.replace(tmp, self.path)
        except PermissionError as exc:
            raise ExcelStoreError(
                "The Excel workbook is locked by another program (e.g. open in Excel). Close it and retry.",
                code="workbook_locked",
            ) from exc
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
        self._cache = None

    @property
    def write_lock(self) -> threading.RLock:
        """Hold it to make "read the ledger, then append" one step (e.g. a duplicate check before a write)."""
        return self._lock

    def _version(self) -> tuple[int, int]:
        stat = self.path.stat()
        return stat.st_mtime_ns, stat.st_size

    # ------------------------------------------------------------------ reading
    def snapshot(self) -> LedgerSnapshot:
        with self._lock:
            if not self.path.exists():
                return LedgerSnapshot([], [], (0, 0))
            version = self._version()
            if self._cache is not None and self._cache.version == version:
                return self._cache
            workbook = self._load(read_only=True)
            try:
                documents = self._read_sheet(workbook[DOCUMENTS_SHEET], DOCUMENT_COLUMNS)
                lines = self._read_sheet(workbook[LINES_SHEET], LINE_COLUMNS)
            except KeyError as exc:
                raise ExcelStoreError("Workbook sheets are missing.", code="workbook_structure") from exc
            finally:
                workbook.close()
            self._cache = LedgerSnapshot(documents, lines, version)
            return self._cache

    def _read_sheet(self, ws: Worksheet, columns: list[Column]) -> list[dict[str, Any]]:
        index = self._column_index(ws, columns)
        rows: list[dict[str, Any]] = []
        for raw in ws.iter_rows(min_row=2, values_only=True):
            if raw is None or all(v is None for v in raw):
                continue
            record: dict[str, Any] = {}
            for column in columns:
                position = index[column.key]
                value = raw[position] if position < len(raw) else None
                record[column.key] = self._parse_cell(column, value)
            if not record.get("document_id"):
                continue
            if "document_type" in record:
                label = record["document_type"]
                record["document_type"] = _LABEL_TO_TYPE.get(label, label)
            rows.append(record)
        return rows

    @staticmethod
    def _parse_cell(column: Column, value: Any) -> Any:
        if column.kind in {"money", "price", "qty", "rate"}:
            return _to_decimal(value)
        if column.kind == "int":
            number = _to_decimal(value)
            return int(number) if number is not None else None
        if column.kind == "date":
            return _to_date(value)
        if column.kind == "datetime":
            return value if isinstance(value, datetime) else None
        return _safe_text(value)

    def get_document(self, document_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        snapshot = self.snapshot()
        doc = next((d for d in snapshot.documents if d["document_id"] == document_id), None)
        if doc is None:
            return None
        lines = sorted(
            (line for line in snapshot.lines if line["document_id"] == document_id),
            key=lambda line: line.get("line_number") or 0,
        )
        return doc, lines

    # ------------------------------------------------------------------ writing
    def append_document(self, document: dict[str, Any], lines: list[dict[str, Any]]) -> None:
        with self._lock:
            if not self.path.exists():
                self.ensure_workbook()
            workbook = self._load(read_only=False)
            docs_ws = workbook[DOCUMENTS_SHEET]
            lines_ws = workbook[LINES_SHEET]
            doc_index = self._column_index(docs_ws, DOCUMENT_COLUMNS)
            line_index = self._column_index(lines_ws, LINE_COLUMNS)
            id_col = doc_index["document_id"] + 1
            for row in range(2, docs_ws.max_row + 1):
                if docs_ws.cell(row=row, column=id_col).value == document["document_id"]:
                    raise ConflictError(
                        f"Document {document['document_id']} already exists in the workbook.", code="excel_duplicate"
                    )
            record = dict(document)
            record["document_type"] = DOCUMENT_TYPE_LABELS.get(record.get("document_type"), record.get("document_type"))
            self._write_row(docs_ws, DOCUMENT_COLUMNS, doc_index, record)
            for line in lines:
                self._write_row(lines_ws, LINE_COLUMNS, line_index, line)
            for ws in (docs_ws, lines_ws):
                ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{max(ws.max_row, 1)}"
            self._atomic_save(workbook)

    def remove_documents(self, document_ids: set[str]) -> int:
        """Delete these documents' rows from both sheets in one atomic write (the previous file stays as .bak).

        Returns the number of rows removed from the Documents sheet. Nothing is written when no row matches.
        """
        if not document_ids:
            return 0
        with self._lock:
            if not self.path.exists():
                return 0
            workbook = self._load(read_only=False)
            docs_ws = workbook[DOCUMENTS_SHEET]
            lines_ws = workbook[LINES_SHEET]
            removed = self._delete_rows(docs_ws, DOCUMENT_COLUMNS, document_ids)
            removed_lines = self._delete_rows(lines_ws, LINE_COLUMNS, document_ids)
            if removed == 0 and removed_lines == 0:
                workbook.close()
                return 0
            for ws in (docs_ws, lines_ws):
                ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{max(ws.max_row, 1)}"
            self._atomic_save(workbook)
            return removed

    def _delete_rows(self, ws: Worksheet, columns: list[Column], document_ids: set[str]) -> int:
        id_col = self._column_index(ws, columns)["document_id"] + 1
        rows = [r for r in range(2, ws.max_row + 1) if ws.cell(row=r, column=id_col).value in document_ids]
        # Delete contiguous runs from the bottom up so the remaining row numbers stay valid.
        runs: list[list[int]] = []
        for row in rows:
            if runs and runs[-1][1] == row - 1:
                runs[-1][1] = row
            else:
                runs.append([row, row])
        for first, last in reversed(runs):
            ws.delete_rows(first, last - first + 1)
        return len(rows)

    @staticmethod
    def _next_row(ws: Worksheet) -> int:
        row = ws.max_row
        while row > 1 and all(cell.value is None for cell in ws[row]):
            row -= 1
        return row + 1

    def _write_row(self, ws: Worksheet, columns: list[Column], index: dict[str, int], values: dict[str, Any]) -> None:
        row = self._next_row(ws)
        for column in columns:
            cell = ws.cell(row=row, column=index[column.key] + 1)
            value = values.get(column.key)
            if column.kind == "text":
                text = _safe_text(value)
                cell.value = text
                if text is not None:
                    cell.data_type = "s"  # never a formula, whatever the content
                    if text.startswith(_FORMULA_PREFIXES):
                        cell.quotePrefix = True
                cell.alignment = Alignment(wrap_text=column.key == "validation_notes", vertical="top")
            elif column.kind in {"money", "price", "qty", "rate"}:
                cell.value = _to_decimal(value)
            elif column.kind == "int":
                cell.value = int(value) if value is not None else None
            elif column.kind == "date":
                cell.value = value if isinstance(value, date) else _to_date(value)
            elif column.kind == "datetime":
                cell.value = value
            fmt = _FORMATS.get(column.kind)
            if fmt and cell.value is not None:
                cell.number_format = fmt

    # ------------------------------------------------------------------ extracts
    def render_extract(
        self,
        documents: list[dict[str, Any]],
        lines: list[dict[str, Any]],
        summary: list[tuple[str, Any]],
    ) -> bytes:
        """A standalone workbook with the ledger's layout that holds only the given rows.

        Used for filtered exports. The ledger file is not opened for writing. ``summary`` fills the
        first sheet: ``(label, value)`` pairs, where a label without a value is a section heading and
        ``("", None)`` is an empty row.
        """
        workbook = Workbook()
        summary_ws = workbook.active
        summary_ws.title = EXTRACT_SUMMARY_SHEET
        self._write_summary_sheet(summary_ws, summary)
        docs_ws = workbook.create_sheet(DOCUMENTS_SHEET)
        lines_ws = workbook.create_sheet(LINES_SHEET)
        self._init_sheet(docs_ws, DOCUMENT_COLUMNS)
        self._init_sheet(lines_ws, LINE_COLUMNS)
        doc_index = {column.key: i for i, column in enumerate(DOCUMENT_COLUMNS)}
        line_index = {column.key: i for i, column in enumerate(LINE_COLUMNS)}
        for document in documents:
            record = dict(document)
            record["document_type"] = DOCUMENT_TYPE_LABELS.get(record.get("document_type"), record.get("document_type"))
            self._write_row(docs_ws, DOCUMENT_COLUMNS, doc_index, record)
        for line in lines:
            self._write_row(lines_ws, LINE_COLUMNS, line_index, line)
        for ws in (docs_ws, lines_ws):
            ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{max(ws.max_row, 1)}"
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    @staticmethod
    def _write_summary_sheet(ws: Worksheet, rows: list[tuple[str, Any]]) -> None:
        ws.sheet_view.rightToLeft = True
        ws.column_dimensions["A"].width = 38
        ws.column_dimensions["B"].width = 70
        for r, (label, value) in enumerate(rows, start=1):
            label_cell = ws.cell(row=r, column=1, value=_safe_text(label))
            if r == 1:
                label_cell.font = Font(bold=True, size=14, color="1F3A4D")
            elif value is None:
                label_cell.font = SECTION_FONT
            else:
                label_cell.font = Font(bold=True)
            if value is None:
                continue
            cell = ws.cell(row=r, column=2)
            if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
                cell.value = _safe_text(value)
                if cell.value is not None:
                    cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right")
            else:
                cell.value = value
                cell.number_format = "0" if isinstance(value, int) else MONEY_FORMAT
                cell.alignment = Alignment(horizontal="right")

    def read_bytes(self) -> bytes:
        """Consistent copy of the workbook (taken under the write lock)."""
        with self._lock:
            if not self.path.exists():
                raise ExcelStoreError("The workbook has not been created yet.", code="workbook_missing")
            return self.path.read_bytes()

    # ------------------------------------------------------------------ info
    def info(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"exists": False}
        snapshot = self.snapshot()
        stat = self.path.stat()
        return {
            "exists": True,
            "filename": self.path.name,
            "size_bytes": stat.st_size,
            "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            "documents": len(snapshot.documents),
            "lines": len(snapshot.lines),
            "simulated_documents": sum(1 for d in snapshot.documents if d.get("ai_model") == SIMULATED_MODEL_LABEL),
        }
