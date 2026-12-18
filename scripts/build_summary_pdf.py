"""Builds docs/implementation_summary.pdf (one-paragraph implementation summary).

Run: backend/.venv/Scripts/python scripts/build_summary_pdf.py
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "implementation_summary.pdf"

TITLE = "Yarzin Sella — Intelligent Document Automation Platform"
SUBTITLE = "Implementation summary · AI &amp; Automation Engineer home assignment"

PARAGRAPH = (
    "The solution is a modular monolith started with a single <i>docker compose up --build</i>: a Python 3.12 / "
    "FastAPI backend (Pydantic, SQLAlchemy on SQLite, OpenPyXL, PyMuPDF, the official Google Gen AI SDK, with the "
    "Anthropic SDK as an optional alternative) behind an "
    "nginx container that serves a Hebrew-first, right-to-left React + TypeScript (strict) backoffice built with Vite, "
    "Tailwind CSS, Lucide and Recharts. Supplier emails are ingested as real RFC 822 / MIME messages through "
    "<i>POST /api/emails/ingest</i>, which decodes Hebrew subjects and filenames, records every attachment and accepts "
    "only PDF, PNG and JPEG files verified by content; an Email Simulator posts realistic sample .eml files to that same "
    "endpoint. Each document passes through one shared pipeline: file validation, PDF text-layer quality checks "
    "(including detection of visually reversed Hebrew), page rendering, and multimodal extraction with Google Gemini "
    "3.1 Flash-Lite by default (Anthropic Claude optional) using the provider's native JSON-schema structured output, "
    "a code-owned prompt-injection guardrail, free-tier request-rate limiting and bounded retries, followed by strict "
    "Pydantic validation with Decimal amounts and deterministic financial checks (line totals, subtotal, VAT and total "
    "with rounding tolerances, required fields, Israeli tax-ID check digits, the 2025 VAT-rate change). Duplicates are "
    "detected by attachment SHA-256 and by supplier, document type and document number; valid documents are appended "
    "atomically, under a process-wide lock and with formula-injection protection, to a single cumulative workbook "
    "(<i>financial_documents.xlsx</i>, Documents and DocumentLines sheets), which is the source of truth for financial "
    "data, while SQLite keeps only technical metadata such as processing history, raw AI output, prompt versions and "
    "regression runs. Documents with blocking issues wait in a review queue where finance users correct and approve "
    "them before anything is written. In the backoffice, prompts are versioned as drafts, compared with a line diff and "
    "explicitly activated or rolled back; a Playground runs the same pipeline on any file and prompt version without "
    "touching production data; and a regression engine scores a prompt version against 14 hand-labelled synthetic "
    "Hebrew documents (field, monetary, classification, supplier, date and line-item metrics that exclude empty-empty "
    "fields, with deterministic line matching and baseline regression flags). Financial dashboards are computed directly "
    "from the Excel workbook, count spending from invoices only so that delivery notes never double count a purchase, "
    "keep price series separate per product, unit and currency; any filtered view (period, type, file format, "
    "supplier, site) can be exported as a separate Excel extract. Key trade-offs are deliberate: one backend process "
    "with a single background worker instead of a queue, Excel rather than a database as the ledger, no authentication "
    "in the MVP, and an explicitly labelled DEMO MODE with simulated responses for the bundled samples so the system "
    "runs without credentials; LIVE MODE requires the user's own API key, uses the real model and never switches "
    "silently to simulated responses, another model or another provider (an exhausted free-tier quota is reported as "
    "such). The repository includes 173 automated backend tests and frontend tests (all passing; start-up was "
    "verified from a clean clone) and a command-line live evaluation tool. Measured live with Gemini 3.1 "
    "Flash-Lite on the 14 reference documents and 6 unseen ones, every response passed schema validation, no "
    "amount was misread and overall field accuracy was 98.5–99.3%, the remaining errors being in text fields such "
    "as names; a candidate prompt was rejected because it degraded the unseen documents. Results on such a small "
    "synthetic dataset are an indication, not proof of production accuracy."
)

HTML = f"""
<h1>{TITLE}</h1>
<p class="sub">{SUBTITLE}</p>
<p class="body">{PARAGRAPH}</p>
"""

CSS = """
* { font-family: sans-serif; }
h1 { font-size: 17px; color: #1f3a4d; margin-bottom: 2px; }
p.sub { font-size: 10px; color: #5a6672; margin-top: 0; margin-bottom: 14px; }
p.body { font-size: 10.2px; line-height: 1.55; text-align: justify; color: #17212b; }
"""


def main() -> None:
    story = pymupdf.Story(html=HTML, user_css=CSS)
    writer = pymupdf.DocumentWriter(str(OUT))
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (56, 60, -56, -60)
    more = True
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()
    doc = pymupdf.open(OUT)
    doc.set_metadata({"title": TITLE, "subject": "Implementation summary", "author": "Assignment submission"})
    doc.saveIncr()
    print(f"wrote {OUT} ({doc.page_count} page)")


if __name__ == "__main__":
    main()
