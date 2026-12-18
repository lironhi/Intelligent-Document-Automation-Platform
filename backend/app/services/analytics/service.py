"""Financial analytics computed from the Excel ledger (the source of truth).

Rules:
* Spending is computed from invoices only. Delivery notes describe the same purchases and are
  reported separately (counts and quantities), so nothing is counted twice.
* Amounts are grouped by currency; the headline figures use ILS. Rows without a currency are
  reported as such instead of being silently assumed to be ILS.
* Price series are keyed by product + unit + currency, so prices in incompatible units or
  currencies are never mixed in one series.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from app.core.text import normalize_company_name, normalize_for_compare, normalize_identifier, normalize_unit
from app.services.excel.workbook import ExcelStore

PRIMARY_CURRENCY = "ILS"
ZERO = Decimal("0")


@dataclass(frozen=True)
class AnalyticsFilters:
    date_from: date | None = None
    date_to: date | None = None
    supplier: str | None = None  # supplier key
    site: str | None = None  # site key
    document_type: str | None = None
    product: str | None = None  # product key
    file_type: str | None = None  # "pdf" | "image" (format of the source attachment)

    def without_type_and_product(self) -> AnalyticsFilters:
        return replace(self, document_type=None, product=None)


FILE_KINDS = {".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image"}


def file_kind(doc: dict[str, Any]) -> str | None:
    """Format of the attachment the row was extracted from, from the "Source filename" column."""
    name = (doc.get("source_filename") or "").strip().lower()
    dot = name.rfind(".")
    return FILE_KINDS.get(name[dot:]) if dot >= 0 else None


def supplier_key(doc: dict[str, Any]) -> str:
    tax = normalize_identifier(doc.get("supplier_tax_id"))
    return f"tax:{tax}" if len(tax) >= 5 else f"name:{normalize_company_name(doc.get('supplier_name'))}"


def site_key(doc: dict[str, Any]) -> str:
    return normalize_for_compare(doc.get("target_site")) or "(none)"


def product_key(line: dict[str, Any], currency: str | None) -> str:
    return "|".join(
        [
            normalize_for_compare(line.get("product_name")),
            normalize_unit(line.get("unit_of_measure")) or "",
            currency or "",
        ]
    )


def _f(value: Decimal | None) -> float | None:
    return None if value is None else float(value.quantize(Decimal("0.01")))


class AnalyticsService:
    def __init__(self, excel: ExcelStore):
        self.excel = excel

    # ------------------------------------------------------------------ helpers
    def _data(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        snapshot = self.excel.snapshot()
        return snapshot.documents, snapshot.lines

    @staticmethod
    def _names(docs: list[dict[str, Any]], key_fn, field: str) -> dict[str, str]:
        """Display name per key: the most frequent spelling."""
        counters: dict[str, Counter[str]] = defaultdict(Counter)
        for doc in docs:
            if doc.get(field):
                counters[key_fn(doc)][doc[field]] += 1
        return {key: counter.most_common(1)[0][0] for key, counter in counters.items()}

    def _filter(
        self, docs: list[dict[str, Any]], f: AnalyticsFilters, *, ignore_type: bool = False
    ) -> list[dict[str, Any]]:
        out = []
        for doc in docs:
            doc_date = doc.get("document_date")
            if f.date_from and (doc_date is None or doc_date < f.date_from):
                continue
            if f.date_to and (doc_date is None or doc_date > f.date_to):
                continue
            if f.supplier and supplier_key(doc) != f.supplier:
                continue
            if f.site and site_key(doc) != f.site:
                continue
            if not ignore_type and f.document_type and doc.get("document_type") != f.document_type:
                continue
            if f.file_type and file_kind(doc) != f.file_type:
                continue
            out.append(doc)
        return out

    def _filter_by_product(
        self, docs: list[dict[str, Any]], lines: list[dict[str, Any]], f: AnalyticsFilters
    ) -> list[dict[str, Any]]:
        if not f.product:
            return docs
        currency_by_doc = {d["document_id"]: d.get("currency") for d in docs}
        doc_ids = {
            line["document_id"]
            for line in lines
            if line["document_id"] in currency_by_doc
            and product_key(line, currency_by_doc[line["document_id"]]) == f.product
        }
        return [d for d in docs if d["document_id"] in doc_ids]

    @staticmethod
    def _invoices(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [d for d in docs if d.get("document_type") == "invoice"]

    # ------------------------------------------------------------------ endpoints
    def summary(self, f: AnalyticsFilters, *, needs_review: int) -> dict[str, Any]:
        docs, lines = self._data()
        filtered = self._filter_by_product(self._filter(docs, f), lines, f)
        return self._summarize(filtered, needs_review=needs_review)

    def extract(self, f: AnalyticsFilters) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        """Ledger rows matching the filters (ledger order), their product lines and their summary.

        Everything comes from one snapshot, so the figures always describe exactly the exported rows.
        """
        docs, lines = self._data()
        selected = self._filter_by_product(self._filter(docs, f), lines, f)
        ids = {d["document_id"] for d in selected}
        selected_lines = [line for line in lines if line["document_id"] in ids]
        return selected, selected_lines, self._summarize(selected, needs_review=0)

    def _summarize(self, filtered: list[dict[str, Any]], *, needs_review: int) -> dict[str, Any]:
        invoices = self._invoices(filtered)
        delivery_notes = [d for d in filtered if d.get("document_type") == "delivery_note"]
        by_currency: dict[str, Decimal] = defaultdict(lambda: ZERO)
        without_total = 0
        for inv in invoices:
            if inv.get("total_amount") is None:
                without_total += 1
                continue
            by_currency[inv.get("currency") or "UNKNOWN"] += inv["total_amount"]
        primary_total = by_currency.get(PRIMARY_CURRENCY, ZERO)
        primary_count = sum(
            1 for i in invoices if i.get("currency") == PRIMARY_CURRENCY and i.get("total_amount") is not None
        )
        vat = sum((i.get("vat_amount") or ZERO for i in invoices if i.get("currency") == PRIMARY_CURRENCY), ZERO)
        return {
            "currency": PRIMARY_CURRENCY,
            "total_spend": _f(primary_total),
            "total_vat": _f(vat),
            "average_invoice": _f(primary_total / primary_count) if primary_count else None,
            "spend_by_currency": {k: _f(v) for k, v in sorted(by_currency.items())},
            "invoices": len(invoices),
            "invoices_without_total": without_total,
            "delivery_notes": len(delivery_notes),
            "documents": len(filtered),
            "suppliers": len({supplier_key(d) for d in filtered}),
            "sites": len({site_key(d) for d in filtered if d.get("target_site")}),
            "needs_review": needs_review,
            "spend_basis": "Invoices only (delivery notes are excluded to avoid double counting).",
        }

    def by_supplier(self, f: AnalyticsFilters) -> list[dict[str, Any]]:
        docs, lines = self._data()
        filtered = self._filter_by_product(self._filter(docs, f, ignore_type=True), lines, f)
        names = self._names(docs, supplier_key, "supplier_name")
        totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
        counts: Counter[str] = Counter()
        dn_counts: Counter[str] = Counter()
        for doc in filtered:
            key = supplier_key(doc)
            if doc.get("document_type") == "invoice":
                counts[key] += 1
                if doc.get("currency") == PRIMARY_CURRENCY and doc.get("total_amount") is not None:
                    totals[key] += doc["total_amount"]
            elif doc.get("document_type") == "delivery_note":
                dn_counts[key] += 1
        keys = set(counts) | set(dn_counts)
        rows = [
            {
                "key": key,
                "supplier": names.get(key, key),
                "total": _f(totals.get(key, ZERO)),
                "invoices": counts[key],
                "delivery_notes": dn_counts[key],
            }
            for key in keys
        ]
        return sorted(rows, key=lambda r: (-(r["total"] or 0), r["supplier"]))

    def by_site(self, f: AnalyticsFilters) -> list[dict[str, Any]]:
        docs, lines = self._data()
        filtered = self._filter_by_product(self._filter(docs, f, ignore_type=True), lines, f)
        names = self._names(docs, site_key, "target_site")
        totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
        counts: Counter[str] = Counter()
        dn_counts: Counter[str] = Counter()
        for doc in filtered:
            key = site_key(doc)
            if doc.get("document_type") == "invoice":
                counts[key] += 1
                if doc.get("currency") == PRIMARY_CURRENCY and doc.get("total_amount") is not None:
                    totals[key] += doc["total_amount"]
            elif doc.get("document_type") == "delivery_note":
                dn_counts[key] += 1
        keys = set(counts) | set(dn_counts)
        rows = [
            {
                "key": key,
                "site": names.get(key, "ללא אתר"),
                "total": _f(totals.get(key, ZERO)),
                "invoices": counts[key],
                "delivery_notes": dn_counts[key],
            }
            for key in keys
        ]
        return sorted(rows, key=lambda r: (-(r["total"] or 0), r["site"]))

    def monthly(self, f: AnalyticsFilters) -> list[dict[str, Any]]:
        docs, lines = self._data()
        filtered = self._filter_by_product(self._filter(docs, f, ignore_type=True), lines, f)
        spend: dict[str, Decimal] = defaultdict(lambda: ZERO)
        invoices: Counter[str] = Counter()
        delivery: Counter[str] = Counter()
        for doc in filtered:
            if doc.get("document_date") is None:
                continue
            month = doc["document_date"].strftime("%Y-%m")
            if doc.get("document_type") == "invoice":
                invoices[month] += 1
                if doc.get("currency") == PRIMARY_CURRENCY and doc.get("total_amount") is not None:
                    spend[month] += doc["total_amount"]
            elif doc.get("document_type") == "delivery_note":
                delivery[month] += 1
        months = sorted(set(invoices) | set(delivery))
        return [
            {"month": m, "spend": _f(spend.get(m, ZERO)), "invoices": invoices[m], "delivery_notes": delivery[m]}
            for m in months
        ]

    def products(self, f: AnalyticsFilters) -> list[dict[str, Any]]:
        docs, lines = self._data()
        invoices = {d["document_id"]: d for d in self._invoices(self._filter(docs, f, ignore_type=True))}
        series: dict[str, dict[str, Any]] = {}
        for line in lines:
            doc = invoices.get(line["document_id"])
            if doc is None or line.get("unit_price") is None or not line.get("product_name"):
                continue
            key = product_key(line, doc.get("currency"))
            entry = series.setdefault(
                key,
                {
                    "key": key,
                    "product_name": line["product_name"],
                    "unit": line.get("unit_of_measure"),
                    "currency": doc.get("currency"),
                    "points": 0,
                    "suppliers": set(),
                },
            )
            entry["points"] += 1
            entry["suppliers"].add(doc.get("supplier_name"))
        rows = [{**e, "suppliers": sorted(s for s in e["suppliers"] if s)} for e in series.values()]
        return sorted(rows, key=lambda r: (-r["points"], r["product_name"]))

    def price_trend(self, f: AnalyticsFilters, product: str) -> dict[str, Any]:
        docs, lines = self._data()
        invoices = {d["document_id"]: d for d in self._invoices(self._filter(docs, f, ignore_type=True))}
        points = []
        meta: dict[str, Any] | None = None
        for line in lines:
            doc = invoices.get(line["document_id"])
            if doc is None or line.get("unit_price") is None:
                continue
            if product_key(line, doc.get("currency")) != product:
                continue
            meta = meta or {
                "product_name": line["product_name"],
                "unit": line.get("unit_of_measure"),
                "currency": doc.get("currency"),
            }
            points.append(
                {
                    "date": doc["document_date"].isoformat() if doc.get("document_date") else None,
                    "unit_price": float(line["unit_price"]),
                    "quantity": float(line["quantity"]) if line.get("quantity") is not None else None,
                    "supplier": doc.get("supplier_name"),
                    "site": doc.get("target_site"),
                    "document_id": doc["document_id"],
                    "document_number": doc.get("document_number"),
                }
            )
        points.sort(key=lambda p: (p["date"] or "", p["document_id"]))
        change = None
        dated = [p for p in points if p["date"]]
        if len(dated) >= 2 and dated[0]["unit_price"]:
            change = round((dated[-1]["unit_price"] - dated[0]["unit_price"]) / dated[0]["unit_price"], 4)
        return {"key": product, **(meta or {}), "points": points, "change_ratio": change}

    def delivery_notes(self, f: AnalyticsFilters) -> dict[str, Any]:
        docs, lines = self._data()
        notes = [d for d in self._filter(docs, f, ignore_type=True) if d.get("document_type") == "delivery_note"]
        ids = {d["document_id"] for d in notes}
        site_names = self._names(docs, site_key, "target_site")
        by_site: Counter[str] = Counter(site_key(d) for d in notes)
        quantities: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
        names: dict[tuple[str, str], str] = {}
        for line in lines:
            if line["document_id"] not in ids or line.get("quantity") is None:
                continue
            key = (normalize_for_compare(line.get("product_name")), normalize_unit(line.get("unit_of_measure")) or "")
            quantities[key] += line["quantity"]
            names.setdefault(key, line.get("product_name") or "")
        top = sorted(quantities.items(), key=lambda kv: -kv[1])[:10]
        return {
            "count": len(notes),
            "by_site": [{"site": site_names.get(k, "ללא אתר"), "count": c} for k, c in by_site.most_common()],
            "top_products": [{"product_name": names[k], "unit": k[1] or None, "quantity": float(q)} for k, q in top],
        }

    def filter_options(self) -> dict[str, Any]:
        docs, _ = self._data()
        supplier_names = self._names(docs, supplier_key, "supplier_name")
        site_names = self._names(docs, site_key, "target_site")
        dates = [d["document_date"] for d in docs if d.get("document_date")]
        return {
            "suppliers": sorted(({"key": k, "label": v} for k, v in supplier_names.items()), key=lambda o: o["label"]),
            "sites": sorted(({"key": k, "label": v} for k, v in site_names.items()), key=lambda o: o["label"]),
            "date_min": min(dates).isoformat() if dates else None,
            "date_max": max(dates).isoformat() if dates else None,
        }
