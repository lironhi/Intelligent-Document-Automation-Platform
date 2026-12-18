# Prompt experiment: candidate v3 vs active v1 — not activated

17 December 2026 · `gemini-3.1-flash-lite` · free tier · `LLM_EFFORT=medium` · `GEMINI_MEDIA_RESOLUTION=auto` · same documents and model settings for both arms.

## Why

The first live runs of prompt v1 (README §15) showed four recurring error patterns:
1. the Sharon site name ("המטבח המרכזי - לוד") miscopied, although the PDF text layer is exact;
2. `delivery_date` filled on a delivery note that prints a single date;
3. line discounts returned as `0.00` where the invoice prints no line discount;
4. the customer name misread on scans and photos.

Pattern 4 is a character-reading error on images. Fixing it through the prompt would mean writing the expected name into it, so it was out of scope.

## Candidate

Prompt v3 is v1 plus generic clarifications. No supplier, value or label from the evaluation sets was added. The exact diff:

```diff
+- Digital PDFs come with a text layer that holds the exact printed characters. Use the page images to see which value belongs to which label, row or column, then copy names, numbers and codes from the text layer character for character. A value can wrap onto the next line: join it. Without a text layer (scans and photos), read every character carefully from the images.
-- target_site / target_kitchen: copy the delivery site and kitchen exactly as printed.
+- document_date: the document's own date ("תאריך"). delivery_date: only when a separate delivery date is printed (for example "תאריך אספקה"). When a document prints a single date - delivery notes included - put it in document_date and leave delivery_date null.
+- target_site / target_kitchen: copy the complete printed values. A site name can itself contain words such as "מטבח" (for example a central kitchen); it is still the site.
-- discount: document-level discount amount as a positive number. If only a percentage is printed, return null and add a warning.
+- discount: document-level discount amount as a positive number. When a percentage and an amount are both printed (for example "הנחה 5%" and "120.00-"), return the amount. If only a percentage is printed, return null and add a warning.
-- Copy quantity, unit_price, discount and line_total as printed.
+- Copy quantity, unit_price and line_total as printed.
+- Line discount: only when that row prints its own discount. Leave it null when the table has no discount column or the cell is empty; a document-level discount below the totals is not a line discount.
+- Missing is not zero: return null for any value that is not printed, and 0 only when a zero is printed.
```

For the candidate runs, one sentence was also removed from the code-owned document wrapper (`services/extraction/prompting.py`): "When the text layer and the images disagree, trust the images." It contradicts the text-layer rule above. Both changes were reverted afterwards.

## Decision rule (fixed before the candidate runs)

Activate v3 only if all three hold, averaged over the runs:
- overall field accuracy is higher on **both** sets: the 14 reference documents and the 6 unseen documents;
- monetary and document-total accuracy are not lower;
- there are no new hallucinated financial values.

The unseen set (`scripts/generate_unseen_set.py`) has new suppliers, products, sites and layouts, and was not used to write v3.

## Results

| Dataset | Prompt | Run | Overall | Monetary | Document totals | Line fields | Line F1 | Missing | Hallucinated | Outcomes | Report |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 14 reference | v1 | 1 | 99.2% (865/872) | 100% | 100% | 100% | 100% | 2 | 1 | 11 ✓ · 2 review · 1 unsupported | `20261217-101019_all…` |
| 14 reference | v1 | 2 | 98.6% (867/879) | 97.3% | 100% | 99.0% | 100% | 0 | 8 | same | `20261217-101447_all…` |
| 14 reference | v3 | 1 | 99.0% (864/873) | 100% | 100% | 99.4% | 100% | 1 | 2 | same | `20261217-114712_all…` |
| 14 reference | v3 | 2 | 99.5% (867/871) | 100% | 100% | 100% | 100% | 0 | 0 | same | `20261217-114943_all…` |
| 6 unseen | v1 | 1 | 98.9% (267/270) | 98.4% | 92.9% | 100% | 100% | 1 | 0 | 5 ✓ · 1 review | `20261217-113706_unseen…` |
| 6 unseen | v1 | 2 | 99.3% (268/270) | 100% | 100% | 100% | 100% | 0 | 0 | 6 ✓ | `20261217-113859_unseen…` |
| 6 unseen | v3 | 1 | **97.8%** (266/272) | 100% | 100% | **97.9%** | 100% | 0 | 2 | 6 ✓ | `20261217-114217_unseen…` |
| 6 unseen | v3 | 2 | **97.8%** (266/272) | 100% | 100% | **97.9%** | 100% | 0 | 2 | 6 ✓ | `20261217-114433_unseen…` |

**Averages.**
- **14 reference documents:** v1 98.9% → v3 99.3%.
- **6 unseen documents:** v1 99.1% → v3 **97.8%**.

**Tokens.** v3 adds about 255 input tokens per document (2,537 vs 2,282 on the reference set). Output is unchanged.

**Latency.** It is not comparable between the arms: free-tier latency drifted during the day (v1 model-call median 3.4 s in the morning; 9–21 s for every run around noon).

## What changed

**Fixed by v3, as intended:**
- the delivery date inferred on the Golan delivery note (0 of 2 runs, against 3 of 3 for v1);
- `0.00` line discounts on the Galil invoices (0 of 2, against 2 of 3);
- the missed 2% discount on the unseen dry-goods scan (0 of 2, against 1 of 2);
- monetary and document-total accuracy were 100% in every v3 run.

**Not fixed:**
- the Sharon site was still miscopied once ("המרכזי - לוד");
- customer-name misreads on scans and photos are unchanged, as expected.

**New errors caused by v3:**
- **Product names split.** On the unseen beverages invoice (both runs), "מים מינרליים 1.5 ליטר (שישייה)" lost "(שישייה)" to the `description` field, and the same happened to the "סודה" line. On the coffee invoice (one run), "שקיקים" and "יח'" moved to `description` in the same way. The PDF text layer breaks long product names over two lines, and the new instruction to copy from the text layer made the model treat the second line as a description.
- **Delivery date dropped** on one Sharon scan, where a "תאריך אספקה" is printed: the new delivery-date rule made the model too cautious once.
- **Document number reversed** on the Sharon scan in one run ("1133-2026" for "2026-1133"). This is a right-to-left reading error that may be random, but it was not seen with v1.

## Decision

**Not activated.** v3 is better on the documents whose errors it was written against, and worse on documents it had never seen. That is the overfitting the regression step is there to catch. v1 stays active, and the wrapper sentence and the prompts are back to their previous state.

**Next candidate (not run).** Keep the date, line-discount, document-discount and missing-is-not-zero rules, which worked. Drop the text-layer sentence that split product names. Evaluate it on a **new** unseen set: this one has now been used for one decision, so it is no longer a clean held-out set.
