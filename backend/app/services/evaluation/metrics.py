"""Evaluation of an extraction against manually defined ground truth.

Definitions (also documented in the README):

* A field is *scored* when the expected or the extracted value is non-null. Fields that are null in
  both are excluded, so empty fields cannot inflate accuracy.
* outcome = correct | incorrect (both present, different) | missing (expected, not extracted)
  | unexpected (extracted, expected null).
* field accuracy  = correct / scored
* missing rate    = missing / expected-present
* unexpected rate = unexpected / extracted-present
* Monetary values match within ±0.01; quantities within ±0.001.
* Line items are matched deterministically, each line at most once: (1) identical product code,
  (2) identical normalised product name, (3) name similarity >= 0.80, best pairs first with ties
  broken by printed order. Repeated products therefore stay separate lines.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any

from app.core.text import (
    normalize_company_name,
    normalize_for_compare,
    normalize_identifier,
    normalize_unit,
    parse_date,
    parse_decimal,
)
from app.services.extraction.schema import DOCUMENT_FIELDS, LINE_FIELDS, MONETARY_DOCUMENT_FIELDS, MONETARY_LINE_FIELDS

MONEY_TOLERANCE = Decimal("0.01")
QUANTITY_TOLERANCE = Decimal("0.001")
FUZZY_NAME_THRESHOLD = 0.80


def _decimal_equal(tolerance: Decimal) -> Callable[[Any, Any], bool]:
    def compare(a: Any, b: Any) -> bool:
        try:
            da, db = parse_decimal(a), parse_decimal(b)
        except ValueError:
            return False
        return da is not None and db is not None and abs(da - db) <= tolerance

    return compare


def _date_equal(a: Any, b: Any) -> bool:
    try:
        return parse_date(a) == parse_date(b)
    except ValueError:
        return False


def _norm_equal(normaliser: Callable[[Any], Any]) -> Callable[[Any, Any], bool]:
    def compare(a: Any, b: Any) -> bool:
        return normaliser(a) == normaliser(b)

    return compare


def _company_equal(a: Any, b: Any) -> bool:
    return normalize_company_name(a) == normalize_company_name(b)


DOC_COMPARATORS: dict[str, Callable[[Any, Any], bool]] = {
    "document_type": _norm_equal(lambda v: str(v).lower()),
    "document_number": _norm_equal(normalize_identifier),
    "supplier_name": _company_equal,
    "supplier_tax_id": _norm_equal(normalize_identifier),
    "customer_name": _company_equal,
    "customer_tax_id": _norm_equal(normalize_identifier),
    "document_date": _date_equal,
    "delivery_date": _date_equal,
    "purchase_order_number": _norm_equal(normalize_identifier),
    "target_site": _norm_equal(normalize_for_compare),
    "target_kitchen": _norm_equal(normalize_for_compare),
    "currency": _norm_equal(lambda v: str(v).upper()),
    "subtotal": _decimal_equal(MONEY_TOLERANCE),
    "discount": _decimal_equal(MONEY_TOLERANCE),
    "vat_rate": _decimal_equal(QUANTITY_TOLERANCE),
    "vat_amount": _decimal_equal(MONEY_TOLERANCE),
    "total_amount": _decimal_equal(MONEY_TOLERANCE),
}
LINE_COMPARATORS: dict[str, Callable[[Any, Any], bool]] = {
    "product_name": _norm_equal(normalize_for_compare),
    "product_code": _norm_equal(normalize_identifier),
    "description": _norm_equal(normalize_for_compare),
    "quantity": _decimal_equal(QUANTITY_TOLERANCE),
    "unit_of_measure": _norm_equal(normalize_unit),
    "unit_price": _decimal_equal(MONEY_TOLERANCE),
    "discount": _decimal_equal(MONEY_TOLERANCE),
    "line_total": _decimal_equal(MONEY_TOLERANCE),
    "vat_rate": _decimal_equal(QUANTITY_TOLERANCE),
}


def _present(value: Any) -> bool:
    return value is not None and value != ""


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


@dataclass
class FieldOutcome:
    field: str
    expected: Any
    actual: Any
    outcome: str  # correct | incorrect | missing | unexpected

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "expected": _jsonable(self.expected),
            "actual": _jsonable(self.actual),
            "outcome": self.outcome,
        }


@dataclass
class Counts:
    correct: int = 0
    incorrect: int = 0
    missing: int = 0
    unexpected: int = 0

    @property
    def scored(self) -> int:
        return self.correct + self.incorrect + self.missing + self.unexpected

    @property
    def expected_present(self) -> int:
        return self.correct + self.incorrect + self.missing

    @property
    def actual_present(self) -> int:
        return self.correct + self.incorrect + self.unexpected

    def add(self, outcome: str) -> None:
        setattr(self, outcome, getattr(self, outcome) + 1)

    def merge(self, other: Counts) -> None:
        for name in ("correct", "incorrect", "missing", "unexpected"):
            setattr(self, name, getattr(self, name) + getattr(other, name))

    def to_dict(self) -> dict[str, Any]:
        return {
            "correct": self.correct,
            "incorrect": self.incorrect,
            "missing": self.missing,
            "unexpected": self.unexpected,
            "scored": self.scored,
            "accuracy": ratio(self.correct, self.scored),
            "missing_rate": ratio(self.missing, self.expected_present),
            "unexpected_rate": ratio(self.unexpected, self.actual_present),
        }


def ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def compare_field(name: str, expected: Any, actual: Any, comparator: Callable[[Any, Any], bool]) -> FieldOutcome | None:
    exp_present, act_present = _present(expected), _present(actual)
    if not exp_present and not act_present:
        return None
    if exp_present and not act_present:
        return FieldOutcome(name, expected, actual, "missing")
    if act_present and not exp_present:
        return FieldOutcome(name, expected, actual, "unexpected")
    return FieldOutcome(name, expected, actual, "correct" if comparator(expected, actual) else "incorrect")


# --- Line matching -------------------------------------------------------------------


def match_lines(
    expected: list[dict[str, Any]], actual: list[dict[str, Any]]
) -> list[tuple[int | None, int | None, str]]:
    """Return (expected_index, actual_index, method) tuples covering every line exactly once."""
    free_exp = set(range(len(expected)))
    free_act = set(range(len(actual)))
    pairs: list[tuple[int | None, int | None, str]] = []

    def exact_pass(key: Callable[[dict[str, Any]], str], method: str) -> None:
        for ei in sorted(free_exp):
            k = key(expected[ei])
            if not k:
                continue
            candidates = sorted(ai for ai in free_act if key(actual[ai]) == k)
            if candidates:
                ai = candidates[0]
                free_exp.discard(ei)
                free_act.discard(ai)
                pairs.append((ei, ai, method))

    exact_pass(lambda line: normalize_identifier(line.get("product_code")), "product_code")
    exact_pass(lambda line: normalize_for_compare(line.get("product_name")), "product_name")

    scored: list[tuple[float, int, int]] = []
    for ei in free_exp:
        for ai in free_act:
            a = normalize_for_compare(expected[ei].get("product_name"))
            b = normalize_for_compare(actual[ai].get("product_name"))
            if a and b:
                similarity = SequenceMatcher(None, a, b).ratio()
                if similarity >= FUZZY_NAME_THRESHOLD:
                    scored.append((similarity, ei, ai))
    for _, ei, ai in sorted(scored, key=lambda item: (-item[0], item[1], item[2])):
        if ei in free_exp and ai in free_act:
            free_exp.discard(ei)
            free_act.discard(ai)
            pairs.append((ei, ai, "fuzzy_name"))

    pairs.extend((ei, None, "unmatched") for ei in sorted(free_exp))
    pairs.extend((None, ai, "unexpected") for ai in sorted(free_act))
    return sorted(pairs, key=lambda p: (p[0] if p[0] is not None else 10_000, p[1] if p[1] is not None else 10_000))


# --- Case evaluation -----------------------------------------------------------------


@dataclass
class CaseEvaluation:
    document_fields: list[FieldOutcome] = field(default_factory=list)
    line_pairs: list[dict[str, Any]] = field(default_factory=list)
    doc_counts: Counts = field(default_factory=Counts)
    line_counts: Counts = field(default_factory=Counts)
    money_counts: Counts = field(default_factory=Counts)
    classification_correct: bool = False
    supplier_correct: bool | None = None
    document_number_correct: bool | None = None
    dates_correct: int = 0
    dates_expected: int = 0
    expected_lines: int = 0
    extracted_lines: int = 0
    matched_lines: int = 0

    def metrics(self) -> dict[str, Any]:
        overall = Counts()
        overall.merge(self.doc_counts)
        overall.merge(self.line_counts)
        return {
            "document_fields": self.doc_counts.to_dict(),
            "line_fields": self.line_counts.to_dict(),
            "monetary": self.money_counts.to_dict(),
            "overall": overall.to_dict(),
            "classification_correct": self.classification_correct,
            "supplier_correct": self.supplier_correct,
            "document_number_correct": self.document_number_correct,
            "dates_correct": self.dates_correct,
            "dates_expected": self.dates_expected,
            "expected_lines": self.expected_lines,
            "extracted_lines": self.extracted_lines,
            "matched_lines": self.matched_lines,
            "line_recall": ratio(self.matched_lines, self.expected_lines),
            "line_precision": ratio(self.matched_lines, self.extracted_lines),
        }

    def comparison(self) -> dict[str, Any]:
        return {
            "document_fields": [f.to_dict() for f in self.document_fields],
            "lines": self.line_pairs,
        }


def evaluate_case(expected: dict[str, Any], actual: dict[str, Any] | None) -> CaseEvaluation:
    """Compare an extraction (canonical JSON dict, or None if the pipeline failed) with ground truth."""
    actual = actual or {}
    result = CaseEvaluation()
    for name in DOCUMENT_FIELDS:
        outcome = compare_field(name, expected.get(name), actual.get(name), DOC_COMPARATORS[name])
        if outcome is None:
            continue
        result.document_fields.append(outcome)
        result.doc_counts.add(outcome.outcome)
        if name in MONETARY_DOCUMENT_FIELDS:
            result.money_counts.add(outcome.outcome)
    by_field = {f.field: f for f in result.document_fields}

    result.classification_correct = (
        by_field.get("document_type") is not None and by_field["document_type"].outcome == "correct"
    )
    if _present(expected.get("supplier_tax_id")):
        result.supplier_correct = by_field["supplier_tax_id"].outcome == "correct"
    elif _present(expected.get("supplier_name")):
        result.supplier_correct = by_field["supplier_name"].outcome == "correct"
    if _present(expected.get("document_number")):
        result.document_number_correct = by_field["document_number"].outcome == "correct"
    for name in ("document_date", "delivery_date"):
        if _present(expected.get(name)):
            result.dates_expected += 1
            result.dates_correct += int(by_field[name].outcome == "correct")

    exp_lines = list(expected.get("line_items") or [])
    act_lines = list(actual.get("line_items") or [])
    result.expected_lines, result.extracted_lines = len(exp_lines), len(act_lines)
    for ei, ai, method in match_lines(exp_lines, act_lines):
        pair: dict[str, Any] = {
            "expected_index": ei,
            "actual_index": ai,
            "match": method,
            "product": (exp_lines[ei] if ei is not None else act_lines[ai or 0]).get("product_name"),
            "fields": [],
        }
        if ei is not None and ai is not None:
            result.matched_lines += 1
            for name in LINE_FIELDS:
                outcome = compare_field(name, exp_lines[ei].get(name), act_lines[ai].get(name), LINE_COMPARATORS[name])
                if outcome is None:
                    continue
                pair["fields"].append(outcome.to_dict())
                result.line_counts.add(outcome.outcome)
                if name in MONETARY_LINE_FIELDS:
                    result.money_counts.add(outcome.outcome)
        result.line_pairs.append(pair)
    return result


def aggregate(evaluations: list[CaseEvaluation]) -> dict[str, Any]:
    doc, line, money, overall = Counts(), Counts(), Counts(), Counts()
    classification = supplier_total = supplier_ok = number_total = number_ok = 0
    dates_ok = dates_total = expected_lines = extracted_lines = matched = 0
    for ev in evaluations:
        doc.merge(ev.doc_counts)
        line.merge(ev.line_counts)
        money.merge(ev.money_counts)
        overall.merge(ev.doc_counts)
        overall.merge(ev.line_counts)
        classification += int(ev.classification_correct)
        if ev.supplier_correct is not None:
            supplier_total += 1
            supplier_ok += int(ev.supplier_correct)
        if ev.document_number_correct is not None:
            number_total += 1
            number_ok += int(ev.document_number_correct)
        dates_ok += ev.dates_correct
        dates_total += ev.dates_expected
        expected_lines += ev.expected_lines
        extracted_lines += ev.extracted_lines
        matched += ev.matched_lines
    recall = ratio(matched, expected_lines)
    precision = ratio(matched, extracted_lines)
    f1 = round(2 * recall * precision / (recall + precision), 4) if recall and precision else None
    return {
        "cases": len(evaluations),
        "overall": overall.to_dict(),
        "document_fields": doc.to_dict(),
        "line_fields": line.to_dict(),
        "monetary": money.to_dict(),
        "classification_accuracy": ratio(classification, len(evaluations)),
        "supplier_accuracy": ratio(supplier_ok, supplier_total),
        "document_number_accuracy": ratio(number_ok, number_total),
        "date_accuracy": ratio(dates_ok, dates_total),
        "line_recall": recall,
        "line_precision": precision,
        "line_f1": f1,
        "expected_lines": expected_lines,
        "extracted_lines": extracted_lines,
        "matched_lines": matched,
    }
