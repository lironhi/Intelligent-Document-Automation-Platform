# Submission checklist

What remains before submission, in order. Everything else is done and verified (see [`COMPLIANCE_AUDIT.md`](COMPLIANCE_AUDIT.md)).

## 1. Verify LIVE extraction — ✅ done on 17 December 2026

Every step in the table below passed with your Gemini key. That covers the check, the smoke test, three 14-document runs (two at the default settings, one at high resolution), the pytest live tests (2 passed) and the LIVE email → Excel flow in an isolated Docker project. Results are in README §15 and [`live_evaluation/`](live_evaluation/). `--effort low` was not run: at `medium` the API reported no thinking tokens, so there was little to save. The rest of this section stays here for re-runs, for example after a prompt change.

**Configuration** (repository root; `.env` is git-ignored):

```bash
cp .env.example .env
# APP_MODE=live
# GEMINI_API_KEY=<your own key from Google AI Studio>
# (defaults: LLM_PROVIDER=gemini, LLM_MODEL=gemini-3.1-flash-lite)
```

Free tier: send only the bundled synthetic documents, or documents you are explicitly authorised to share, because Google may use free-tier content to improve its products. Limits are per Google Cloud project; check them in AI Studio → Rate limits.

**Commands.** Run them locally from `backend/` (`python -m …`), or with Docker after `docker compose up -d --build` as `docker compose exec backend python -m …`.

| Step | Command | Expected |
|---|---|---|
| Key and model | `python -m app.tools.live_evaluation check` | `OK gemini-3.1-flash-lite: available …` (no tokens billed) |
| Smoke test (one real Hebrew invoice) | `python -m app.tools.live_evaluation smoke` | `Schema validation: PASSED`, field-by-field comparison, tokens (incl. thinking), latency |
| Full 14-document dataset | `python -m app.tools.live_evaluation run` | report in `docs/live_evaluation/` |
| Thinking-level comparison (optional) | `python -m app.tools.live_evaluation run --effort low` | second report, to compare quality, tokens and latency |
| Pytest live smoke | `RUN_LIVE_TESTS=1 pytest -m live tests/test_live_smoke.py -s` | 2 passed |
| Email → Excel in LIVE mode | `docker compose up --build` with the key, then Email Simulator → *שליחת כל הדוגמאות* | documents committed to Excel; dashboard updated |

That is about 50 requests in total, on the free tier at no cost. Measured: about $0.0025 per document at paid prices, and no 429s at 10 requests per minute (README §15). If a step stops with `ai_quota_exhausted`, the daily quota is used up: continue after the reset (midnight Pacific time).

**How to read the results:**
1. First look at monetary accuracy, line-item F1, missing fields and hallucinated values. Wrong amounts are the costly failure.
2. Then look at latency (p95) and tokens per document.
3. Keep `LLM_EFFORT=low` only if it is within about 1 point on monetary accuracy and line F1, and does not add hallucinated values.

**If extraction errors appear:**
1. Read *Every difference from ground truth* in the report.
2. Change the prompt only for a **systematic**, prompt-addressable error, such as units consistently misread or VAT taken from the wrong line. Do it as a **draft** in *ניהול פרומפטים*.
3. Run a regression on the *development* set, confirm on *held-out*, and activate only if nothing gets worse.
4. **Never edit ground-truth labels to raise a score.** If a label looks wrong, check it against the rendered document and document the correction separately.

**After a new live run, update the documents with the measured numbers** (done for the 17 December runs):
- README §15: the LIVE results table.
- `scripts/build_summary_pdf.py`: last sentence of the paragraph. Rebuild with `backend/.venv/Scripts/python scripts/build_summary_pdf.py`.

## 2. Final local checks

```bash
cd backend && pytest && ruff check . && ruff format --check .      # expect 173 passed, 2 skipped (the 2 live tests run with RUN_LIVE_TESTS=1)
cd frontend && npm run typecheck && npm test && npm run build
```

## 3. GitHub (your action — nothing has been committed or pushed)

Keep the employer's PDF outside the repository, or in `docs/assignment/`, which is git-ignored. The personal video notes (`docs/VIDEO_*.md`) are git-ignored too.

```bash
git init -b main
git config user.name "<your name>"
git config user.email "<your GitHub noreply address or email>"   # the address is public in the commit history
git add -A
git status --short               # check: no .env, no data/ except data/.gitkeep, no node_modules/.venv/dist,
                                 # no home-assignment-*.pdf, no docs/VIDEO_*.md (expect about 230 files)
git commit -m "Yarzin Sella intelligent document automation"
```

Then create an **empty** repository on github.com, with no README and no license, and push:

```bash
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```

If the GitHub CLI is installed, `gh repo create <repo> --public --source . --push` does both steps.

**Public or private:**
- **Public is the simplest.** The repository contains only synthetic data and no secrets.
- **Private:** the assignment asks to give view access to the address given in it. On a personal GitHub account, a collaborator gets write access, because read-only access needs an organisation.

**After the push:**
- Check that GitHub Actions (`.github/workflows/ci.yml`) passes.
- Open the README on GitHub and check that the links and screenshots render.
- If a key is ever committed by mistake, revoke it immediately in Google AI Studio → API keys. Rewriting the history is not enough.

## 4. Record the video

Follow `docs/VIDEO_RECORDING_GUIDE.md`, `docs/VIDEO_CHECKLIST.md` and `docs/VIDEO_NARRATION_HE.md`. These are local and git-ignored; the English outline is [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md). Key points:
- **Separate demo stack.** `docker compose stop`, then `docker compose -p yarzindemo up -d --build`. Your current stack and its data stay untouched; `docker compose -p yarzindemo down -v` resets only the demo.
- **LIVE mode** (`APP_MODE=live` in `.env`), a fresh daily quota, and a browser window at least 1440 px wide.
- **Never show `.env`.** If you have to record in DEMO mode, say so on camera.

## 5. Send

The assignment's instructions:
- **To:** the careers address given in the assignment.
- **Subject:** your full name and your ID number (שם מלא, תעודת זהות).
- **Body:**
  1. the GitHub repository link;
  2. the PDF with one paragraph on the implementation (`docs/implementation_summary.pdf`, attached);
  3. the video link (incoming email → Excel updated → Backoffice).
- **Optionally,** one line with the measured LIVE results and the model used.
