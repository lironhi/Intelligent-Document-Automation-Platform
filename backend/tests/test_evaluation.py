from __future__ import annotations

import copy

from app.services.evaluation.metrics import DOC_COMPARATORS, aggregate, compare_field, evaluate_case, match_lines
from tests.conftest import load_expected


def test_field_outcomes_and_null_null_exclusion() -> None:
    cmp = DOC_COMPARATORS["total_amount"]
    assert compare_field("total_amount", "100.00", "100.004", cmp).outcome == "correct"
    assert compare_field("total_amount", "100.00", "100.02", cmp).outcome == "incorrect"
    assert compare_field("total_amount", "100.00", None, cmp).outcome == "missing"
    assert compare_field("total_amount", None, "5", cmp).outcome == "unexpected"
    assert compare_field("total_amount", None, None, cmp) is None  # not scored


def test_normalised_comparisons() -> None:
    assert (
        compare_field("supplier_name", 'ירקות השרון בע"מ', "ירקות השרון", DOC_COMPARATORS["supplier_name"]).outcome
        == "correct"
    )
    assert (
        compare_field("document_date", "2026-11-05", "05/11/2026", DOC_COMPARATORS["document_date"]).outcome
        == "correct"
    )
    assert (
        compare_field("document_number", "IN-55018", "IN 55018", DOC_COMPARATORS["document_number"]).outcome
        == "correct"
    )


def test_perfect_extraction_scores_100_percent() -> None:
    expected = load_expected("inv_galil_2026_10")
    evaluation = evaluate_case(expected, copy.deepcopy(expected))
    metrics = evaluation.metrics()
    assert metrics["overall"]["accuracy"] == 1.0
    assert metrics["line_recall"] == metrics["line_precision"] == 1.0
    assert metrics["classification_correct"] and metrics["supplier_correct"]


def test_errors_are_counted_not_hidden() -> None:
    expected = load_expected("inv_sharon_2026_09")
    actual = copy.deepcopy(expected)
    actual["total_amount"] = "9999.00"  # incorrect
    actual["customer_tax_id"] = None  # missing
    actual["purchase_order_number"] = "PO-1"  # unexpected (expected null)
    actual["line_items"].pop()  # missing line
    metrics = evaluate_case(expected, actual).metrics()
    doc = metrics["document_fields"]
    assert (doc["incorrect"], doc["missing"], doc["unexpected"]) == (1, 1, 1)
    assert metrics["monetary"]["incorrect"] == 1
    assert metrics["matched_lines"] == metrics["expected_lines"] - 1
    assert metrics["line_recall"] < 1.0


def test_failed_pipeline_counts_every_expected_field_missing() -> None:
    expected = load_expected("inv_sharon_2026_09")
    metrics = evaluate_case(expected, None).metrics()
    assert metrics["overall"]["accuracy"] == 0.0
    assert metrics["document_fields"]["missing"] == metrics["document_fields"]["scored"]
    assert not metrics["classification_correct"]


def test_line_matching_keeps_repeated_products_and_uses_codes_first() -> None:
    expected = [
        {"product_code": "4108", "product_name": "לחמניות קייזר"},
        {"product_code": "4109", "product_name": "לחמניות מלא"},
        {"product_code": "4108", "product_name": "לחמניות קייזר"},
    ]
    actual = [
        {"product_code": "4108", "product_name": "לחמניות קייזר"},
        {"product_code": None, "product_name": "לחמניות מלאות"},
        {"product_code": "4108", "product_name": "לחמניות קייזר"},
        {"product_code": "9999", "product_name": "משהו אחר לגמרי"},
    ]
    pairs = match_lines(expected, actual)
    matched = [(e, a, m) for e, a, m in pairs if e is not None and a is not None]
    assert (0, 0, "product_code") in matched and (2, 2, "product_code") in matched
    assert (1, 1, "fuzzy_name") in matched
    assert (None, 3, "unexpected") in pairs


def test_aggregate_micro_averages() -> None:
    good = evaluate_case(load_expected("inv_galil_2026_10"), load_expected("inv_galil_2026_10"))
    bad = evaluate_case(load_expected("inv_sharon_2026_09"), None)
    agg = aggregate([good, bad])
    assert agg["cases"] == 2
    assert agg["classification_accuracy"] == 0.5
    total_scored = good.metrics()["overall"]["scored"] + bad.metrics()["overall"]["scored"]
    assert agg["overall"]["scored"] == total_scored
    assert 0 < agg["overall"]["accuracy"] < 1
