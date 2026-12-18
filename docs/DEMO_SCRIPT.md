# Demo video script (5–6 minutes)

Audience: the Yarzin Sella hiring team. The assignment asks for a live demonstration of the full flow: incoming email → Excel updated → management through the Backoffice. The video therefore uses **LIVE mode** with a supplier email the system has never seen, so it cannot be mistaken for prepared DEMO data.

## Preparation

1. **Separate demo stack.**
   1. `docker compose stop` sets the usual stack aside; its data is kept.
   2. Set `APP_MODE=live` and your own `GEMINI_API_KEY` in `.env`.
   3. Run `docker compose -p yarzindemo up -d --build`.
   4. Check that http://localhost:8080 shows the green `LIVE · gemini-3.1-flash-lite` badge.
   5. Run `docker compose -p yarzindemo exec backend python -m app.tools.live_evaluation check`.
2. **Starting data.** In *סימולטור דוא"ל*, press **שליחת כל הדוגמאות** (about 15 Gemini calls). Leave the coffee invoice in *דורש בדיקה* for the review scene.
3. **Regression runs**, prepared in *בדיקות רגרסיה*, each on its own dataset:
   - v1 on *All* (14 documents);
   - v1 on *Unseen* (6 documents);
   - v2 on *Unseen*, which is compared against v1.
4. **Quota.** Preparation, a rehearsal and the recording make about 90 free-tier requests, and the daily quota resets at midnight Pacific time. After a rehearsal, delete the documents it created in *מסמכים* (select → **מחיקה**); emails left without documents are deleted too, so the unseen email can be sent again. `docker compose -p yarzindemo down -v` resets only the demo stack.
5. **Screen.** Use a clean browser profile at ≥ 1440 px. Never show `.env` or the API key.

## Script

| Time | Screen | What to show | Requirement |
|---|---|---|---|
| 0:00 | Dashboard | Pipeline strip and LIVE badge; the business problem and the solution | Business understanding |
| 0:30 | Editor: `fixtures/unseen/emails/u01_barak_clean_invoice.eml` | Raw RFC 822/MIME: encoded Hebrew headers, `Message-ID`, text and HTML body, PDF attachment in base64; a supplier absent from the samples | Real email payload |
| 1:05 | *סימולטור דוא"ל* → **העלאת קובץ .eml** | Steps התקבל → עיבוד וחילוץ AI → אימות → רישום באקסל → נקלט; the decoded subject and sender in *הודעות שנקלטו לאחרונה* | Automatic ingestion |
| 1:40 | **פתיחת המסמך** | *שדות שחולצו*, *שורות מוצרים (6)* with line discounts, *היסטוריית עיבוד* (Google Gemini, model, time, tokens, cost) | Extraction; LIVE proof |
| 2:30 | **ייצוא לאקסל** → *הקובץ המצטבר המלא* → Excel | New row in *Documents* (C-77412) and its 6 rows in *DocumentLines* | Excel as the cumulative source of truth |
| 2:55 | Simulator | Same `.eml` again → *כפול* with no AI call; **קובץ PDF פגום** → *נכשל* with an explanation | Duplicates; controlled failures |
| 3:20 | *מסמכים* → *דורש בדיקה* → coffee invoice | Validator explains the 59.00 difference; **אישור חריג** with a note → **אימות ורישום באקסל** | Finance-user review |
| 4:00 | *לוח בקרה* | Spending by supplier and by site, monthly trend, tomato unit-price trend; filters (period, document type, file format, supplier, site) with active-filter chips; **ייצוא הסינון לאקסל** downloads only the filtered rows plus a *Summary* sheet | Dashboards; Excel as a usable source |
| 4:25 | *ניהול פרומפטים* | v1 active, v2 draft, line diff, activation history, *מה הפרומפט לא יכול לשנות* (enforced in code) | Prompt management |
| 4:50 | *מעבדת מסמכים* | Upload `fixtures/unseen/documents/new_inv_fruit_2026_12_photo.jpg`, run with v2; "nothing was written" notice | Run a sample through the pipeline |
| 5:15 | *בדיקות רגרסיה* | v1 metrics on *All* and *Unseen*; the v2-vs-v1 verdict; mention that v3 was rejected (`docs/live_evaluation/PROMPT_EXPERIMENT_V3.md`) | Measured Hebrew extraction quality |
| 5:50 | Dashboard or README | One-command start, architecture and trade-offs | Clarity |

## If something fails while recording

- **A slow call:** free-tier calls occasionally take up to about 110 s. Keep talking, or cut it in editing.
- **A per-minute limit or a timeout:** the document shows *נכשל* with a Hebrew explanation. Press **ניסיון חוזר**.
- **The daily quota is used up** (`ai_quota_exhausted`): stop and continue after the reset. The system never switches to another model or to DEMO responses, and the video must not either.
- **Do not present DEMO results as live.** If you have to record in DEMO mode, say so on camera.
