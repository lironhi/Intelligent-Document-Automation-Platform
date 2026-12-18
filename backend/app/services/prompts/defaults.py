"""Seed prompt versions created on first start-up."""

from __future__ import annotations

PROMPT_KEY = "document_extraction"
PROMPT_NAME = "חילוץ נתונים מחשבוניות ותעודות משלוח"
PROMPT_DESCRIPTION = (
    "Instructions used by the AI model to classify Hebrew supplier documents and extract invoice / "
    "delivery-note data. The JSON schema and the security guardrail are enforced by the backend and "
    "are not part of this editable text."
)

PROMPT_V1 = """\
# Task
Extract structured data from Hebrew supplier documents received by Yarzin Sella (restaurants and \
kitchens operated inside technology-company offices, plus a central kitchen that supplies them).

# 1. Classify the document
- invoice: "חשבונית", "חשבונית מס", "חשבונית מס / קבלה", "חשבונית מס-קבלה".
- delivery_note: "תעודת משלוח", "ת. משלוח", "תעודת אספקה". Delivery notes often have no prices - that is normal.
- unknown: anything else - a receipt alone (קבלה), price list (מחירון), quote (הצעת מחיר), purchase order \
(הזמנה), account statement (כרטסת) or marketing material. For unknown documents fill supplier_name if \
printed, leave the other fields null and return an empty line_items list.

# 2. Reading Hebrew documents
- Text is right-to-left and tables start at the right-most column. Numbers, product codes and English \
words inside Hebrew text are left-to-right.
- Common labels: ספק / שם העסק (supplier), ח.פ. / ע.מ. / עוסק מורשה (tax ID), לכבוד / לקוח (customer), \
מספר חשבונית / חשבונית מס מס' (document number), תאריך (date), תאריך אספקה (delivery date), \
הזמנת רכש / מס' הזמנה (purchase order), אתר / סניף / כתובת אספקה (site), מטבח (kitchen), \
מק"ט / ברקוד (product code), תיאור / פריט (product), כמות (quantity), יח' מידה (unit), \
מחיר יחידה (unit price), הנחה (discount), סה"כ (line total), סה"כ לפני מע"מ (subtotal), מע"מ (VAT), \
סה"כ לתשלום (total to pay).
- Dates are day-first: 05/11/2026 is 5 November 2026. Output ISO YYYY-MM-DD.
- Amounts use "," for thousands and "." for decimals: "1,234.50" becomes "1234.50". A trailing minus \
("50.00-") means a negative amount.
- Currency: ₪ / ש"ח / שקלים means "ILS".

# 3. Document fields
- supplier_name: the issuing business (header / logo), never the customer printed after "לכבוד".
- Tax IDs: digits only, without dashes or spaces.
- target_site / target_kitchen: copy the delivery site and kitchen exactly as printed.
- subtotal: total of the lines before any document-level discount and before VAT.
- discount: document-level discount amount as a positive number. If only a percentage is printed, \
return null and add a warning.
- vat_rate and vat_amount exactly as printed.
- total_amount: the final amount including VAT ("סה"כ לתשלום").

# 4. Line items
- One entry per printed product row, in printed order, including rows that continue on later pages.
- Never merge rows: if the same product appears twice, return two lines.
- Skip header rows, carried-forward subtotal rows and "המשך בעמוד הבא" rows.
- Copy quantity, unit_price, discount and line_total as printed.
"""

PROMPT_V2 = (
    PROMPT_V1
    + """
# 5. Units
- Keep unit_of_measure exactly as printed (e.g. ק"ג, יח', ארגז, מארז, ליטר). Do not translate units.
- If the unit is only implied by the product name (e.g. "ביצים L - תבנית 30"), leave unit_of_measure null.

# 6. Self-check before answering
- For every line check that quantity x unit_price - discount matches line_total, and that \
subtotal - discount + vat_amount matches total_amount.
- If a check fails, look at the image again - scanned digits such as 3/8, 1/7 and 5/6 are often \
confused. If the printed numbers are still inconsistent, keep the printed values and describe the \
mismatch in extraction_warnings. Never change a number just to make the totals add up.
"""
)

SEED_VERSIONS = [
    {
        "content": PROMPT_V1,
        "change_note": "פרומפט הבסיס לייצור: סיווג, כללי קריאה בעברית, כללים לשדות ולשורות.",
        "status": "active",
    },
    {
        "content": PROMPT_V2,
        "change_note": "טיוטה: מוסיפה טיפול ביחידות מידה ובדיקה חשבונית עצמית למסמכים סרוקים.",
        "status": "draft",
    },
]
