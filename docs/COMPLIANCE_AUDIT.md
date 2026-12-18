# Requirement compliance audit

Last updated: 17 December 2026.

## A. The employer's assignment

The original assignment is the Hebrew PDF "משימת בית: AI & Automation Engineer, ירזין סלע". It was checked locally and is not published in this repository. Every requirement it states:

| Requirement in the assignment | Status | Where / evidence |
|---|---|---|
| The service watches a mailbox; every attached invoice or delivery note is detected and ingested automatically. A real mailbox is not required; a real email payload (headers, body, attachment) must enter the system and be processed end to end | ✅ | `POST /api/emails/ingest` takes raw RFC 822/MIME. The Email Simulator posts real `.eml` files to the same endpoint. Verified in a browser with an **unseen** `.eml` in LIVE mode (README §15). |
| Extract supplier, document number, dates, target site or kitchen, amounts and VAT, and line details (item, quantity, unit, unit price) | ✅ | Strict schema `services/extraction/schema.py`. Measured live on 20 synthetic documents: 100% classification, supplier, numbers, dates and line matching; 98.5–99.3% overall field accuracy (README §15). |
| Data written to one maintained Excel workbook that accumulates over time and is the source of truth | ✅ | `financial_documents.xlsx` (Documents + DocumentLines), atomic appends, dashboards read from it |
| Backoffice — prompt management: view and edit the Hebrew-extraction prompts | ✅ | *ניהול פרומפטים*: versions, drafts, diff, activation, rollback, history; guardrail enforced in code |
| Backoffice — run examples: upload a sample document, run it through the pipeline, see the result | ✅ | *מעבדת מסמכים*: same pipeline, any prompt version, nothing written to production |
| Backoffice — regression tests: run a labelled set and measure extraction quality, so a prompt change does not break what works | ✅ | *בדיקות רגרסיה*: 3 datasets plus the 6-document **unseen** set; 10 metrics; baseline comparison; per-document differences. Used for real to reject prompt v3 (`docs/live_evaluation/PROMPT_EXPERIMENT_V3.md`). |
| Backoffice — dashboards: insights for finance and operations, e.g. costs by supplier and by site, raw-material price trends over time | ✅ | *לוח בקרה*: KPIs, by supplier, by site, monthly, price per product/unit over time, delivery notes kept separate, filters |
| Free choice of technology, with the reasons explained | ✅ | README §5 and §16 |
| End-to-end working system; polish not required | ✅ | Verified from a clean clone, both DEMO (no key) and LIVE (README §15) |
| Ask questions when something is unclear (part of the task) | ⚠️ | No questions were sent. Assumptions are documented in the README instead (fictional data, no real mailbox, Excel as the ledger). Mention this in the interview. |
| Submission: GitHub link, a PDF with **one paragraph** on the implementation, and a video of the full flow (incoming email → Excel updated → Backoffice) | ✅ / ⏳ | `docs/implementation_summary.pdf` (one paragraph, one page). Repository and video are user actions (`SUBMISSION_CHECKLIST.md`). |
| Evaluated: a README that starts the system with one command (clone, run, works) | ✅ | `docker compose up --build`. Without a key it runs in DEMO MODE; with `APP_MODE=live` and a key it runs LIVE. Both verified from a clean clone. |
| Evaluated: product thinking — is the backoffice usable by a non-programmer finance person | ✅ | Hebrew RTL UI, plain-language statuses and explanations, review form with exception approval and notes, no technical steps needed |
| Evaluated: Hebrew extraction quality **and how it was measured** | ✅ | Hand-labelled ground truth, micro-averaged field metrics, line matching, unseen set, run-to-run variance, a documented prompt experiment |
| Evaluated: clarity of code, structure and explanations | ✅ | Modular monolith, typed code, ruff, 173 backend tests, README sections 1–19 |
| Scope: about 1–2 days of net work; stop if far beyond and show prioritisation | ⚠️ | The implementation is larger than a 1–2 day scope (audit, live evaluation tooling, DEMO mode). Expect a question on prioritisation; README §16 explains the trade-offs. |

## B. The detailed written brief

The sections below check the detailed written brief ("PROJECT: Yarzin Sella — Intelligent Document Automation Platform", sections 3–22) from which the project was built.

> **Provider update (16 December 2026):** the default AI provider changed from Anthropic Claude to **Google Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite`, official `google-genai` SDK). Claude remains an optional provider.

> **LIVE verification (17 December 2026):** verified with the user's own key, on the free tier with synthetic documents only:
> - the smoke test;
> - LIVE evaluations of the 14 reference documents and the 6 unseen documents;
> - the LIVE email → Excel flow in Docker;
> - the LIVE browser flow from a clean clone;
> - the 2 pytest live tests.
>
> Results are in README §15 and in [`live_evaluation/`](live_evaluation/).

**Legend:** ✅ met and verified · ⚠️ met with a documented deviation · ⏳ implemented, verification pending · ❌ not met

**Evidence:**
- **Tests:** backend `pytest` (173 passed, 2 live tests skipped without `RUN_LIVE_TESTS=1`; both pass with a Gemini key) and frontend `vitest` (11 passed).
- **LIVE:** `gemini-3.1-flash-lite`, 122 real requests on 17 December 2026.
- **Browser:** real-browser runs in Chrome via Playwright, in DEMO and in LIVE.
- **Docker:** a clean clone, started from an empty volume.

## Summary

| Area | Status |
|---|---|
| Email ingestion, pipeline, validation, duplicates, Excel ledger, backoffice, evaluation, DEMO mode, API, security, tests, Docker, documentation | ✅ |
| **Real AI extraction with live credentials** (P0 "working real AI extraction integration", acceptance criterion "genuine configurable AI extraction integration") | ✅ Verified live with Gemini 3.1 Flash-Lite with prompt v1, on 14 reference documents (3 runs) and 6 unseen documents (2 runs). Every response was schema-valid. Classification, supplier, document number, dates and product-line matching were 100% in every run. Overall field accuracy was 98.5–99.3%. No amount was misread; one missed document discount was caught by validation. The model-call median was 3–21 s depending on free-tier load. The LIVE email → Excel flow works end to end, in Docker and in a browser from a clean clone. Remaining text-field errors are in README §15. Anthropic Claude (optional) was not called live. |
| Video recorded in LIVE mode | ⏳ User action (script and checklist ready) |

## 3. Technology stack

| Requirement | Status | Evidence / note |
|---|---|---|
| React, TS strict, Vite, Tailwind, Lucide, Recharts, data fetching | ✅ | `frontend/package.json` (TanStack Query), `tsconfig.app.json` `strict: true` |
| Python, FastAPI, Pydantic, SQLAlchemy/SQLite, OpenPyXL, PyMuPDF, stdlib email, official SDK, Pytest | ✅ | `backend/requirements*.txt` (`google-genai` SDK by default, `anthropic` SDK optional) |
| Docker, Compose, volumes, env vars, health checks, GitHub Actions | ✅ | `docker-compose.yml`, `.github/workflows/ci.yml` (ruff, pytest, typecheck, vitest, build, compose build) |
| Pinned dependencies / lockfiles | ✅ | exact pins in requirements; `package-lock.json` |
| Modular monolith; no queues, Redis, Postgres, auth infrastructure, agent frameworks | ✅ | one FastAPI process, one SPA, nginx |
| SQLite for technical metadata only; Excel is the financial source of truth, with no duplicated financial data | ✅ | committed document data is read from Excel (`data_source: "excel"`, scenario A). SQLite keeps the raw AI output and the draft extraction of documents that are not committed, as processing records. |

## 4. Project structure

| Requirement | Status | Note |
|---|---|---|
| Monorepo similar to the suggested tree | ⚠️ | Adapted as the brief allows: API schemas live in `api/schemas.py`, and there is no separate `repositories/` layer (services use SQLAlchemy sessions directly), to avoid empty abstraction layers. Otherwise the tree matches. |

## 5. Email ingestion

| Requirement | Status | Evidence |
|---|---|---|
| `POST /api/emails/ingest` accepts real RFC 822 / MIME (raw body or multipart) | ✅ | `test_e2e_scenarios`, Docker run of all 16 `.eml` files |
| Message-ID, From, To, Subject, Date, body, attachment name, type and content | ✅ | `test_email_parser` |
| PDF / PNG / JPEG, multiple attachments, Hebrew subjects and filenames, HTML and plain-text bodies | ✅ | `test_email_parser` (Hebrew display names split across RFC 2047 encoded-words and raw UTF-8 headers fixed and tested in this audit) |
| Unsupported or irrelevant attachments ignored gracefully, with a status | ✅ | `.xlsx` in e07, inline logo in e03 — Hebrew reason shown |
| Email Simulator uses the same endpoint: select, view, upload `.eml`, send, progress, open document | ✅ | browser-verified |
| Valid example `.eml` files with real attachments; no pre-extracted JSON shortcut | ✅ | `fixtures/emails/` (16) |

## 6. Document processing pipeline

| Requirement | Status | Evidence |
|---|---|---|
| One pipeline shared by ingestion, Playground and regression | ✅ | `services/pipeline.py` `DocumentAnalyzer` |
| Steps 1–13 (validation, reliable text layer, rendering, classification, active prompt, structured output, strict schema, financial checks, duplicates, Excel, metadata) | ✅ | `pipeline.py`, `processing.py` |
| Invoice, delivery note, unknown | ✅ | flyer → `UNSUPPORTED` |
| Hebrew RTL, mixed text, Israeli dates, ₪, separators, layouts, tables, scans, missing data, multi-page within limits | ✅ | Parsing and normalisation are tested. Live, Gemini read the Hebrew digital PDFs, the scan, the photos and the 2-page invoice with every amount correct. It still made some text-field errors (README §15). |
| Statuses RECEIVED … FAILED | ✅ | `DocumentStatus` |
| Synchronous where simpler | ✅ | `wait=true` default plus one background worker |

## 7. AI extraction engine

| Requirement | Status | Evidence / note |
|---|---|---|
| Small provider interface; at least one real multimodal provider | ✅ | `providers/base.py`; `GeminiProvider` (default, verified live) and `AnthropicProvider` (optional, unit-tested only — no Claude key), both sending page images and the text layer. |
| Provider, model and key configurable via env; no hardcoded secrets | ✅ | `.env.example`, `Settings`; git-safety scan clean |
| Provider's structured outputs | ✅ | Gemini `response_mime_type=application/json` + `response_json_schema` and Anthropic `output_config.format`, the same schema for both (unit-tested request shape) |
| Document and line fields | ✅ | `ExtractedDocument`, `LineItem`. `document_id` is assigned by the system (`DOC-000001`), not by the model. |
| Nullable fields; never fabricate; null for missing; delivery notes without prices | ✅ | Schema plus guardrail prompt. Measured live: 0–1 hallucinated document field per run (a delivery date inferred on one delivery note), plus, in 2 of 3 runs, 7 line discounts returned as `0.00` where none is printed. No extra lines. |
| Decimal for money | ✅ | amounts are strings, then `Decimal` |
| Document content treated as untrusted | ✅ | code-owned guardrail; e11 contains an injection sentence |
| Metadata: provider, model, prompt version, duration, timestamp, tokens, cost | ✅ | the cost estimate uses model-specific cache prices (fixed in this audit) and is `null` when the price is unknown |
| No fabricated confidence or cost | ✅ | no confidence scores are displayed |

## 8. Validation and reliability

| Requirement | Status | Evidence |
|---|---|---|
| Deterministic checks: required fields, formats, line totals, subtotal, VAT, total, contradictions, rounding tolerances | ✅ | `test_validation` |
| Delivery notes without prices are not rejected | ✅ | `dn_*` cases complete |
| Duplicates by SHA-256 and by supplier + type + number; no false duplicates without a number | ✅ | scenario B, e14/e15, `test_validation` |
| Re-ingestion never duplicates financial data | ✅ | scenario B (workbook SHA-256 unchanged) |
| Safe filenames, limits, nothing executed; graceful errors; failures stay visible; actionable messages | ✅ | e16 corrupt PDF shown as **נכשל** with a Hebrew explanation; retry works |
| Formula-injection protection | ✅ | `test_excel_store` |

## 9. Excel persistence

| Requirement | Status | Evidence |
|---|---|---|
| One cumulative `financial_documents.xlsx`, sheets Documents and DocumentLines (plus About) | ✅ | `test_excel_store`, scenario A |
| Preserve, append, stable IDs, relationships, no duplicates, numbers and dates typed, Hebrew, widths, filters, frozen headers, downloadable | ✅ | `test_excel_store`, header download button |
| Serialised writes and atomic replace; single process documented | ✅ | README §10, §18 |
| Analytics read Excel; tests and regression never modify it | ✅ | scenarios C and D compare the workbook SHA-256 |

## 10. Backoffice

| Requirement | Status | Evidence |
|---|---|---|
| Hebrew-first RTL, professional, loading, empty and error states | ✅ | layout audit: 12 pages × 4 widths, no overflow or clipping, `dir="rtl"`. Fixed in this audit: overflow at 1024 px and on mobile, dashboard KPI tiles at 1280 px, English text on the dashboard and simulator, the corrupt-PDF preview, and line totals hidden in the review form. |
| 10.1 Dashboard: KPIs, supplier, site, monthly, unit-price trend, recent activity, filters, invoices-only spend, separate delivery notes, unit/currency separation | ✅ | `test_analytics`, browser |
| 10.2 Documents: columns, search, filter, sort, detail, preview, fields, lines, warnings, history, Excel download, correction and approval validated before commit | ✅ | `test_needs_review_correction_and_approval`, browser |
| 10.3 Email Simulator | ✅ | browser |
| 10.4 Prompts: view, edit, save version, history, diff, active marker, activate, rollback, drafts separate, version per document, schema kept in code | ✅ | `test_prompts`, browser |
| 10.5 Playground: upload, version, normal pipeline, side by side, fields, lines, warnings, duration, JSON, no production writes | ✅ | scenario C, browser |
| 10.6 Regression: version, dataset, run, field / line / monetary accuracy, missing and unexpected, per document, version comparison, expected vs. actual, failures, *worse* flag, persisted, no Excel writes | ✅ | scenario D, `test_regression_flags_a_worse_prompt`, browser |

## 11–12. Evaluation engine and reference dataset

| Requirement | Status | Evidence / note |
|---|---|---|
| Genuine metrics from hand-defined JSON ground truth; all listed metrics; normalisation; deterministic line matching with repeated products | ✅ | `test_evaluation` |
| Missing counts as an error; unexpected reported; null/null excluded | ✅ | README §12 |
| Development / held-out split | ✅ | 9 / 5 |
| Actual results only; no production-accuracy claims | ✅ | README §15 labels DEMO numbers as simulated |
| 8–12 synthetic Hebrew documents with the listed variation | ⚠️ | **14** documents (slightly above the suggested range): invoices and delivery notes, 4 sites, multi-page, scanned, photos, VAT and discounts, missing data |
| Readable PDFs with correct Hebrew RTL; independent ground truth; MIME emails; the six required edge cases; labelled as demo data | ✅ | `fixtures/`, `X-Demo-Data` header, README note |

## 13. LIVE and DEMO modes

| Requirement | Status | Evidence |
|---|---|---|
| LIVE: real provider, non-fixture uploads, no silent fallback, genuine failures | ✅ | No fallback is tested for both providers: a missing key gives `missing_api_key`, a daily quota gives `ai_quota_exhausted`, and nothing switches to another model, provider or DEMO responses. Verified in Docker: LIVE with Gemini and no key fails explicitly and leaves the workbook unchanged. With the key, all 16 sample emails were processed by real Gemini calls (`simulated: false`), and the corrupted PDF still failed genuinely. |
| DEMO: no credentials, deterministic fixtures, full workflow, clearly labelled, unknown documents rejected | ✅ | banner on every page, `demo_unknown_document` test |
| Fixture results never presented as live | ✅ | UI labels, `metadata.simulated`, SIMULATED-stamped evaluation dry runs |
| Report live results honestly (measured figures, remaining errors, small synthetic set) | ✅ | README §15, §18, summary PDF, `docs/live_evaluation/` |

## 14–15. API, security and configuration

| Requirement | Status | Note |
|---|---|---|
| Suggested endpoints, typed, OpenAPI at `/api/docs`, consistent errors, no paths or secrets exposed | ⚠️ | everything except `POST /api/prompts`, deliberately omitted (one prompt family; editing happens through versions). This is documented in README §13. |
| `.env.example`, secrets git-ignored, limits, content validation, safe paths, traversal protection, injection mitigation, timeouts, bounded retries, safe errors, restricted CORS, server-side keys, safe Excel values | ✅ | the git dry run shows no `.env`, data, caches or personal data among the 230 committable files (including the LIVE evaluation reports, which contain no key or local path; the assignment PDF and the personal video notes are git-ignored) |
| Production needs documented (auth, access control, retention, privacy, secrets) | ✅ | README §17 |

## 16. Automated testing

| Requirement | Status | Evidence |
|---|---|---|
| All 21 listed coverage areas | ✅ | README §14 |
| End-to-end scenarios A–E | ✅ | `test_e2e_scenarios.py` |
| AI mocked in CI; separate live smoke test | ✅ | `test_live_smoke.py` (skipped without a key); the `live_evaluation` CLI |
| Actual counts reported | ✅ | 173 passed, 2 live tests skipped (2 passed with `RUN_LIVE_TESTS=1` and a key); frontend 11 passed |

## 17. Docker and installation

| Requirement | Status | Evidence |
|---|---|---|
| `docker compose up --build` from a clean state; DEMO by default; LIVE instructions | ✅ | verified with a fresh volume in an isolated compose project during this audit |
| Automatic initialisation, no manual migrations or seeds | ✅ | tables, prompts and workbook are created at startup |
| Persistent volume, health checks, startup order, single URL behind nginx | ✅ | data survives `restart backend` |

## 18–20. UX, documentation and demo preparation

| Requirement | Status | Note |
|---|---|---|
| A non-technical user can see arrivals, successes, attention items, extracted data, failure reasons, the active prompt, prompt impact, spend and price trends | ✅ | |
| Hebrew not truncated or wrongly directed; desktop first; all primary actions work | ✅ | Remaining: technical log lines in *היסטוריית עיבוד* are English (README §18). |
| README with sections 1–19, architecture rationale, screenshots of the running app | ✅ | screenshots regenerated from a clean stack in this audit |
| `implementation_summary.pdf`, one paragraph, no unverified claims | ✅ | regenerated |
| `docs/DEMO_SCRIPT.md`: 4–6 minute script, checklist, required configuration | ✅ | English script in the repository; a detailed French recording guide and a Hebrew narration are kept locally (`docs/VIDEO_*.md`, git-ignored) |
| Video recorded | ⏳ | user action; nothing claims a recording exists |

## 22. Acceptance criteria

All criteria are met. "A genuine configurable AI extraction integration exists" was verified with live Gemini calls on 17 December 2026 (README §15), and the implementation was checked against the original assignment PDF (section A). Still open, as user actions: the video, creating and pushing the repository, and sending the submission email.
