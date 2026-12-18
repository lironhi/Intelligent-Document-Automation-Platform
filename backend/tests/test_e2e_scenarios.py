"""End-to-end scenarios through the HTTP API (DEMO provider or scripted test doubles; no network)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.db import session_scope
from app.core.errors import ProviderTimeoutError
from app.models import DocumentRecord
from tests.conftest import DOCUMENTS, EMAILS, ScriptedProvider, file_sha, ingest, load_expected


def workbook(client: TestClient) -> Path:
    return client.app.state.ctx.excel.path  # type: ignore[attr-defined]


def doc_id(email: dict[str, Any], position: int = 0) -> int:
    accepted = [a for a in email["attachments"] if a["accepted"]]
    return accepted[position]["document_id"]


# --- Scenario A ---------------------------------------------------------------------------------


def test_scenario_a_email_to_excel_to_api_to_dashboard(client: TestClient) -> None:
    before = client.get("/api/analytics/summary").json()
    assert before["total_spend"] == 0 and before["documents"] == 0

    email = ingest(client, "e01_sharon_sep.eml")
    assert email["subject"] == "חשבונית מס 2026-0912 - ירקות השרון הירוק"
    assert email["status"] == "COMPLETED"
    # Stored and served exactly as sent (the display name spans two RFC 2047 encoded-words).
    stored = client.get("/api/emails").json()[0]
    assert stored["sender"] == "רונית אזולאי - ירקות השרון הירוק בעמ <invoices@sharon-greens.example>"
    attachment = email["attachments"][0]
    assert attachment["filename"] == "חשבונית_2026-0912.pdf" and attachment["document_status"] == "COMPLETED"

    detail = client.get(f"/api/documents/{attachment['document_id']}").json()
    expected = load_expected("inv_sharon_2026_09")
    assert detail["data_source"] == "excel"
    assert detail["data"]["supplier_name"] == expected["supplier_name"]
    assert detail["data"]["total_amount"] == "3823.2"
    assert len(detail["data"]["line_items"]) == len(expected["line_items"])
    assert detail["metadata"]["simulated"] is True and detail["metadata"]["prompt_label"] == "document_extraction v1"
    steps = [e["step"] for e in detail["events"]]
    for step in (
        "received",
        "duplicate_check",
        "file_validation",
        "preprocessing",
        "ai_extraction",
        "validation",
        "excel",
    ):
        assert step in steps

    listing = client.get("/api/documents", params={"q": "השרון"}).json()
    assert listing["total"] == 1 and listing["items"][0]["in_excel"]

    after = client.get("/api/analytics/summary").json()
    assert after["total_spend"] == pytest.approx(float(expected["total_amount"]))
    assert after["invoices"] == 1 and after["suppliers"] == 1
    assert client.get("/api/excel/info").json()["documents"] == 1

    file_response = client.get(f"/api/documents/{attachment['document_id']}/file")
    assert file_response.status_code == 200 and file_response.content.startswith(b"%PDF")
    assert file_response.headers["x-content-type-options"] == "nosniff"
    download = client.get("/api/excel/download")
    assert download.status_code == 200 and download.content[:2] == b"PK"


# --- Scenario B ---------------------------------------------------------------------------------


def test_scenario_b_same_email_twice_is_a_duplicate_and_excel_is_unchanged(client: TestClient) -> None:
    ingest(client, "e01_sharon_sep.eml")
    sha_before = file_sha(workbook(client))
    second = ingest(client, "e01_sharon_sep.eml")
    assert second["duplicate_of_email_id"] is not None
    assert second["attachments"][0]["document_status"] == "DUPLICATE"
    assert file_sha(workbook(client)) == sha_before
    forwarded = ingest(client, "e14_forwarded_duplicate.eml")  # same file, different email
    assert forwarded["attachments"][0]["document_status"] == "DUPLICATE"
    resent = ingest(client, "e15_sharon_resent_copy.eml")  # different bytes, same supplier+number
    detail = client.get(f"/api/documents/{doc_id(resent)}").json()
    assert detail["status"] == "DUPLICATE" and "באקסל" in detail["duplicate_reason"]
    assert detail["duplicate_of"]["public_id"] == "DOC-000001"
    assert file_sha(workbook(client)) == sha_before
    assert client.get("/api/excel/info").json()["documents"] == 1


# --- Scenario C ---------------------------------------------------------------------------------


def test_scenario_c_playground_never_touches_production(client: TestClient) -> None:
    ingest(client, "e01_sharon_sep.eml")
    sha_before = file_sha(workbook(client))
    docs_before = client.get("/api/documents").json()["total"]
    pdf = DOCUMENTS / "inv_galil_2026_10.pdf"
    response = client.post("/api/playground/extract", files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "VALIDATED"
    assert result["data"]["document_number"] == "88-31045"
    assert result["metadata"]["input_strategy"] == "text_and_images"
    assert result["prompt"]["status"] == "active"
    assert file_sha(workbook(client)) == sha_before
    assert client.get("/api/documents").json()["total"] == docs_before
    # Re-testing a document that is already in Excel is reported, not written.
    sep = DOCUMENTS / "inv_sharon_2026_09.pdf"
    dup = client.post("/api/playground/extract", files={"file": (sep.name, sep.read_bytes(), "application/pdf")}).json()
    assert dup["production_duplicate"]["document_id"] == "DOC-000001"
    # A draft prompt can be tested before activation.
    draft = next(v for v in client.get("/api/prompts/1/versions").json() if v["status"] == "draft")
    run = client.post(
        "/api/playground/extract",
        files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")},
        data={"prompt_version_id": str(draft["id"])},
    ).json()
    assert run["prompt"]["status"] == "draft"
    assert file_sha(workbook(client)) == sha_before


def test_playground_rejects_unknown_document_in_demo_mode(client: TestClient, tmp_path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Some other invoice")
    response = client.post("/api/playground/extract", files={"file": ("x.pdf", doc.tobytes(), "application/pdf")})
    body = response.json()
    assert body["status"] == "FAILED" and body["error_code"] == "demo_unknown_document"
    assert body["data"] is None  # nothing fabricated


# --- Scenario D ---------------------------------------------------------------------------------


def test_scenario_d_regression_metrics_and_isolation(client: TestClient) -> None:
    ingest(client, "e01_sharon_sep.eml")
    sha_before = file_sha(workbook(client))
    docs_before = client.get("/api/documents").json()["total"]
    response = client.post(
        "/api/regression/runs", params={"wait": "true"}, json={"prompt_version_id": 1, "dataset_key": "all"}
    )
    assert response.status_code == 201, response.text
    run = client.get(f"/api/regression/runs/{response.json()['id']}").json()
    assert run["status"] == "COMPLETED" and run["completed_cases"] == run["total_cases"] == 14
    metrics = run["metrics"]
    # The demo fixtures contain documented imperfections, so the score is high but not perfect:
    assert 0.9 < metrics["overall"]["accuracy"] < 1.0
    assert metrics["classification_accuracy"] == 1.0
    assert metrics["line_fields"]["incorrect"] == 2 and metrics["document_fields"]["unexpected"] == 1
    yam = next(c for c in run["cases"] if c["case_id"] == "inv_yam_2026_10_photo")
    wrong = [f for line in yam["comparison"]["lines"] for f in line["fields"] if f["outcome"] == "incorrect"]
    assert wrong == [{"field": "quantity", "expected": "8.5", "actual": "6.5", "outcome": "incorrect"}]
    assert file_sha(workbook(client)) == sha_before
    assert client.get("/api/documents").json()["total"] == docs_before

    # A second run of the active prompt is compared against the first (baseline).
    second = client.post(
        "/api/regression/runs", params={"wait": "true"}, json={"prompt_version_id": 1, "dataset_key": "all"}
    ).json()
    detail = client.get(f"/api/regression/runs/{second['id']}").json()
    assert detail["baseline"]["baseline_run_id"] == run["id"]
    assert detail["baseline"]["verdict"] == "same"
    comparison = client.get("/api/regression/compare", params={"base": run["id"], "candidate": second["id"]}).json()
    assert comparison["regressions"] == []


def test_regression_flags_a_worse_prompt(make_client: Any) -> None:
    perfect = load_expected("inv_sharon_2026_09")
    provider = ScriptedProvider(perfect)
    client = make_client(provider)
    base = client.post(
        "/api/regression/runs", params={"wait": "true"}, json={"prompt_version_id": 1, "dataset_key": "development"}
    ).json()
    worse = dict(perfect, supplier_name="ספק אחר", total_amount="1.00")
    provider.payload = worse
    cand = client.post(
        "/api/regression/runs", params={"wait": "true"}, json={"prompt_version_id": 2, "dataset_key": "development"}
    ).json()
    detail = client.get(f"/api/regression/runs/{cand['id']}").json()
    assert detail["baseline"]["baseline_run_id"] == base["id"]
    assert detail["baseline"]["verdict"] == "worse"
    assert {"overall.accuracy", "monetary.accuracy"} <= set(detail["baseline"]["regressions"])


# --- Scenario E ---------------------------------------------------------------------------------


def test_scenario_e_everything_persists_across_restart(make_client: Any, tmp_path: Path) -> None:
    data_dir = tmp_path / "persistent"
    first = make_client(data_dir=data_dir)
    ingest(first, "e01_sharon_sep.eml")
    ingest(first, "e08_coffee_inconsistent.eml")
    created = first.post("/api/prompts/1/versions", json={"content": "x" * 40 + " new instructions"}).json()
    first.post("/api/prompts/versions/2/activate")
    run = first.post(
        "/api/regression/runs", params={"wait": "true"}, json={"prompt_version_id": 1, "dataset_key": "holdout"}
    ).json()
    sha = file_sha(workbook(first))
    first.__exit__(None, None, None)

    second = make_client(data_dir=data_dir)
    docs = second.get("/api/documents").json()
    assert docs["status_counts"] == {"COMPLETED": 1, "NEEDS_REVIEW": 1}
    assert file_sha(workbook(second)) == sha
    assert second.get("/api/analytics/summary").json()["invoices"] == 1
    versions = {v["id"]: v for v in second.get("/api/prompts/1/versions").json()}
    assert created["id"] in versions and versions[2]["status"] == "active"
    assert second.get(f"/api/regression/runs/{run['id']}").json()["status"] == "COMPLETED"
    history = second.get(f"/api/documents/{docs['items'][0]['id']}/processing-history").json()
    assert len(history) >= 5


# --- Review, retry, failures ----------------------------------------------------------------------


def test_needs_review_correction_and_approval(client: TestClient) -> None:
    email = ingest(client, "e04_yam_photo.eml")
    document_id = doc_id(email)
    detail = client.get(f"/api/documents/{document_id}").json()
    assert detail["status"] == "NEEDS_REVIEW" and detail["data_source"] == "extraction_draft"
    assert any(i["code"] == "line_total_mismatch" and i["severity"] == "error" for i in detail["issues"])
    assert client.get("/api/excel/info").json()["documents"] == 0

    data = detail["data"]
    rejected = client.post(f"/api/documents/{document_id}/review", json={"data": data})
    assert rejected.status_code == 400 and rejected.json()["error"]["code"] == "review_validation_failed"

    data["line_items"][2]["quantity"] = "8.5"  # reviewer reads the photo correctly
    approved = client.post(f"/api/documents/{document_id}/review", json={"data": data, "note": "תוקן לפי המקור"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "COMPLETED"
    final = client.get(f"/api/documents/{document_id}").json()
    assert final["data_source"] == "excel" and final["review_note"] == "תוקן לפי המקור"
    snapshot = client.app.state.ctx.excel.snapshot()  # type: ignore[attr-defined]
    assert snapshot.documents[0]["approval"] == "אושר ידנית"
    assert client.post(f"/api/documents/{document_id}/review", json={"data": data}).status_code == 409


def test_failed_ledger_write_during_review_keeps_the_document_in_review(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.errors import ExcelStoreError

    email = ingest(client, "e04_yam_photo.eml")
    document_id = doc_id(email)
    data = client.get(f"/api/documents/{document_id}").json()["data"]
    data["line_items"][2]["quantity"] = "8.5"
    excel = client.app.state.ctx.excel  # type: ignore[attr-defined]

    def locked(*_: Any) -> None:
        raise ExcelStoreError("The Excel workbook is locked by another program.", code="workbook_locked")

    monkeypatch.setattr(excel, "append_document", locked)
    failed = client.post(f"/api/documents/{document_id}/review", json={"data": data, "note": "תוקן"})
    assert failed.json()["error"]["code"] == "workbook_locked"
    # Not FAILED (a retry would re-run the AI and discard the reviewer's corrections): still in review.
    detail = client.get(f"/api/documents/{document_id}").json()
    assert detail["status"] == "NEEDS_REVIEW" and detail["reviewed_at"] is None

    monkeypatch.undo()
    approved = client.post(f"/api/documents/{document_id}/review", json={"data": data, "note": "תוקן"})
    assert approved.json()["status"] == "COMPLETED"
    assert excel.snapshot().documents[0]["document_id"] == detail["public_id"]


def test_duplicate_check_and_ledger_append_are_one_step(client: TestClient) -> None:
    """Two threads committing the same invoice (worker + review approval) must not both append it."""
    ctx = client.app.state.ctx  # type: ignore[attr-defined]
    first = ingest(client, "e01_sharon_sep.eml")
    assert client.get(f"/api/documents/{doc_id(first)}").json()["status"] == "COMPLETED"
    observed: list[int] = []
    original_snapshot = ctx.excel.snapshot

    def snapshot_seen_by_writer() -> Any:
        # Inside the commit step the ledger lock must already be held by this thread.
        observed.append(int(ctx.excel.write_lock._is_owned()))  # type: ignore[attr-defined]
        return original_snapshot()

    ctx.excel.snapshot = snapshot_seen_by_writer
    try:
        resent = ingest(client, "e15_sharon_resent_copy.eml")
    finally:
        ctx.excel.snapshot = original_snapshot
    assert client.get(f"/api/documents/{doc_id(resent)}").json()["status"] == "DUPLICATE"
    assert observed and all(observed)
    assert ctx.excel.info()["documents"] == 1


def test_workbook_info_counts_rows_from_simulated_responses(client: TestClient) -> None:
    ingest(client, "e01_sharon_sep.eml")
    info = client.get("/api/health").json()["workbook"]
    assert info["documents"] == 1 and info["simulated_documents"] == 1  # DEMO MODE rows are flagged


def test_approval_with_open_issues_requires_a_note(client: TestClient) -> None:
    email = ingest(client, "e08_coffee_inconsistent.eml")
    document_id = doc_id(email)
    data = client.get(f"/api/documents/{document_id}").json()["data"]
    no_note = client.post(f"/api/documents/{document_id}/review", json={"data": data, "accept_with_errors": True})
    assert no_note.json()["error"]["code"] == "review_note_required"
    ok = client.post(
        f"/api/documents/{document_id}/review",
        json={"data": data, "accept_with_errors": True, "note": "הסכום המודפס שגוי - נפתחה פנייה לספק"},
    )
    assert ok.json()["status"] == "COMPLETED"
    assert "חריגה" in client.app.state.ctx.excel.snapshot().documents[0]["approval"]  # type: ignore[attr-defined]


def test_ai_failure_is_visible_and_retryable(make_client: Any) -> None:
    provider = ScriptedProvider(error=ProviderTimeoutError("The AI provider did not answer in time."))
    client = make_client(provider)
    email = ingest(client, "e01_sharon_sep.eml")
    document_id = doc_id(email)
    failed = client.get(f"/api/documents/{document_id}").json()
    assert failed["status"] == "FAILED" and failed["error_code"] == "ai_provider_timeout"
    assert any(e["status"] == "error" and e["step"] == "ai_extraction" for e in failed["events"])
    assert client.get("/api/excel/info").json()["documents"] == 0

    provider.error = None
    provider.payload = load_expected("inv_sharon_2026_09")
    retried = client.post(f"/api/documents/{document_id}/retry").json()
    assert retried["status"] == "COMPLETED"
    assert client.post(f"/api/documents/{document_id}/retry").status_code == 409


def test_invalid_ai_output_fails_schema_validation(make_client: Any) -> None:
    client = make_client(ScriptedProvider({"document_type": "invoice", "total_amount": "lots"}))
    email = ingest(client, "e01_sharon_sep.eml")
    detail = client.get(f"/api/documents/{doc_id(email)}").json()
    assert detail["status"] == "FAILED" and detail["error_code"] == "ai_schema_violation"


def test_every_example_email_reaches_a_terminal_state(client: TestClient) -> None:
    for eml in sorted(EMAILS.glob("*.eml")):
        ingest(client, eml.name)
    counts = client.get("/api/documents").json()["status_counts"]
    assert counts == {"COMPLETED": 10, "NEEDS_REVIEW": 3, "UNSUPPORTED": 1, "DUPLICATE": 2, "FAILED": 1}
    oren = next(e for e in client.get("/api/emails").json() if "IN-55018" in (e["subject"] or ""))
    xlsx = next(a for a in oren["attachments"] if a["filename"].endswith(".xlsx"))
    assert not xlsx["accepted"] and xlsx["ignore_reason"] == "נתמכים רק מסמכי PDF, PNG ו-JPEG (תוכן הקובץ בפורמט אחר)."
    galil = next(e for e in client.get("/api/emails").json() if "PO-77120" in (e["subject"] or ""))
    assert any("תמונה בגוף ההודעה" in (a["ignore_reason"] or "") for a in galil["attachments"])
    # Invoice + delivery note of the same order: spending counts the invoice once.
    suppliers = client.get("/api/analytics/suppliers").json()
    galil_row = next(r for r in suppliers if "גליל" in r["supplier"])
    expected = float(load_expected("inv_galil_2026_10")["total_amount"]) + float(
        load_expected("inv_galil_2026_11")["total_amount"]
    )
    assert galil_row["total"] == pytest.approx(expected) and galil_row["delivery_notes"] == 1


def test_async_ingestion_can_be_polled(client: TestClient) -> None:
    email = ingest(client, "e03_galil_invoice_and_dn.eml", wait="false")
    deadline = time.time() + 20
    while time.time() < deadline:
        current = client.get(f"/api/emails/{email['id']}").json()
        if current["status"] == "COMPLETED":
            break
        time.sleep(0.1)
    assert current["status"] == "COMPLETED"
    assert {a["document_status"] for a in current["attachments"] if a["accepted"]} == {"COMPLETED"}


def test_malformed_and_oversized_payloads(make_client: Any) -> None:
    client = make_client(max_email_mb=0.05)
    bad = client.post("/api/emails/ingest", content=b"hello world", headers={"content-type": "message/rfc822"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "malformed_email"
    big = client.post("/api/emails/ingest", content=b"x" * 80_000, headers={"content-type": "message/rfc822"})
    assert big.status_code == 413
    upload = client.post(
        "/api/emails/ingest",
        files={"file": ("e.eml", (EMAILS / "e16_corrupted_pdf.eml").read_bytes(), "message/rfc822")},
    )
    assert upload.status_code == 201
    assert upload.json()["attachments"][0]["document_status"] == "FAILED"
    assert client.get("/api/documents/9999").status_code == 404


def test_example_emails_api_uses_real_mime(client: TestClient) -> None:
    examples = client.get("/api/emails/examples").json()
    assert len(examples) == 16
    first = next(e for e in examples if e["key"] == "e03_galil_invoice_and_dn")
    assert first["subject"].startswith("הזמנה PO-77120")
    assert sum(a["previewable"] for a in first["attachments"]) == 2
    raw = client.get("/api/emails/examples/e03_galil_invoice_and_dn/raw")
    assert raw.headers["content-type"].startswith("message/rfc822") and b"Message-ID" in raw.content
    preview = client.get("/api/emails/examples/e03_galil_invoice_and_dn/attachments/2")
    assert preview.status_code == 200 and preview.content.startswith(b"%PDF")
    assert client.get("/api/emails/examples/..%2F..%2Fsecret/raw").status_code == 404


def test_health_and_openapi(client: TestClient) -> None:
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["mode"] == "demo" and health["ai"]["simulated"] is True
    assert health["workbook"]["exists"]
    schema = client.get("/api/openapi.json").json()
    for path in (
        "/api/emails/ingest",
        "/api/documents/{document_id}",
        "/api/playground/extract",
        "/api/regression/runs",
    ):
        assert path in schema["paths"]


def test_filtered_excel_export_through_the_api(client: TestClient) -> None:
    # Two PDF invoices, one PDF delivery note and one PNG delivery note reach the ledger.
    for name in ("e01_sharon_sep.eml", "e03_galil_invoice_and_dn.eml", "e06_golan_dn_photo.eml"):
        ingest(client, name)
    sha_before = file_sha(workbook(client))

    notes = client.get("/api/excel/export", params={"document_type": "delivery_note"})
    assert notes.status_code == 200 and notes.content[:2] == b"PK"
    assert notes.headers["x-document-count"] == "2"
    assert 'filename="financial_documents_delivery_notes.xlsx"' in notes.headers["content-disposition"]
    photos = client.get("/api/excel/export", params={"file_type": "image"})
    assert photos.headers["x-document-count"] == "1"
    assert client.get("/api/analytics/summary", params={"file_type": "pdf"}).json()["documents"] == 3
    assert client.get("/api/excel/export", params={"file_type": "docx"}).status_code == 422

    # Exports never modify the cumulative workbook, and the full download is still the ledger itself.
    assert file_sha(workbook(client)) == sha_before
    assert client.get("/api/excel/download").content == workbook(client).read_bytes()


# --- Deleting documents -------------------------------------------------------------------------


def test_deleted_document_leaves_no_trace_and_the_same_email_can_be_sent_again(client: TestClient) -> None:
    ctx = client.app.state.ctx  # type: ignore[attr-defined]
    first = ingest(client, "e01_sharon_sep.eml")
    document_id = doc_id(first)
    spend = client.get("/api/analytics/summary").json()["total_spend"]
    assert spend > 0

    response = client.post("/api/documents/delete", json={"document_ids": [document_id]})

    assert response.status_code == 200
    assert response.json() == {"deleted": ["DOC-000001"], "excel_rows_removed": 1, "emails_deleted": 1}
    snapshot = ctx.excel.snapshot()
    assert snapshot.documents == [] and snapshot.lines == []
    assert workbook(client).with_suffix(".xlsx.bak").exists()
    assert client.get(f"/api/documents/{document_id}").status_code == 404
    assert client.get("/api/emails").json() == []
    assert not list(ctx.storage.root.rglob("*.pdf"))

    again = ingest(client, "e01_sharon_sep.eml")
    assert again["duplicate_of_email_id"] is None
    assert again["attachments"][0]["document_status"] == "COMPLETED"
    # A deleted document's ID is never reused.
    assert client.get(f"/api/documents/{doc_id(again)}").json()["public_id"] == "DOC-000002"
    assert client.get("/api/analytics/summary").json()["total_spend"] == pytest.approx(spend)


def test_deleting_an_original_keeps_its_duplicate_and_their_shared_file(client: TestClient) -> None:
    original = doc_id(ingest(client, "e01_sharon_sep.eml"))
    copy = doc_id(ingest(client, "e01_sharon_sep.eml"))
    assert client.get(f"/api/documents/{copy}").json()["status"] == "DUPLICATE"

    result = client.delete(f"/api/documents/{original}").json()

    assert result["excel_rows_removed"] == 1 and result["emails_deleted"] == 1
    remaining = client.get(f"/api/documents/{copy}").json()
    assert remaining["status"] == "DUPLICATE" and remaining["duplicate_of"] is None
    assert client.get(f"/api/documents/{copy}/file").status_code == 200
    emails = client.get("/api/emails").json()
    assert len(emails) == 1 and emails[0]["duplicate_of_email_id"] is None


def test_deleting_one_document_of_an_email_keeps_the_email_and_the_other_document(client: TestClient) -> None:
    email = ingest(client, "e03_galil_invoice_and_dn.eml")
    ids = [doc_id(email, 0), doc_id(email, 1)]
    types = {i: client.get(f"/api/documents/{i}").json()["document_type"] for i in ids}
    note = next(i for i in ids if types[i] == "delivery_note")
    invoice = next(i for i in ids if types[i] == "invoice")

    result = client.post("/api/documents/delete", json={"document_ids": [note]}).json()

    assert result["excel_rows_removed"] == 1 and result["emails_deleted"] == 0
    stored = client.get(f"/api/emails/{email['id']}").json()
    assert [a["document_id"] for a in stored["attachments"] if a["accepted"]].count(None) == 1
    ledger = client.app.state.ctx.excel.snapshot()  # type: ignore[attr-defined]
    assert [d["document_type"] for d in ledger.documents] == ["invoice"]
    assert client.get(f"/api/documents/{invoice}").json()["data_source"] == "excel"


def test_documents_still_processing_cannot_be_deleted(client: TestClient) -> None:
    ctx = client.app.state.ctx  # type: ignore[attr-defined]
    document_id = doc_id(ingest(client, "e01_sharon_sep.eml"))
    sha_before = file_sha(workbook(client))
    with session_scope(ctx.session_factory) as session:
        session.get(DocumentRecord, document_id).status = "PROCESSING"

    response = client.post("/api/documents/delete", json={"document_ids": [document_id]})

    assert response.status_code == 409 and response.json()["error"]["code"] == "document_busy"
    assert client.get(f"/api/documents/{document_id}").status_code == 200
    assert file_sha(workbook(client)) == sha_before
    assert client.post("/api/documents/delete", json={"document_ids": [999]}).status_code == 404
    assert client.post("/api/documents/delete", json={"document_ids": []}).status_code == 422
