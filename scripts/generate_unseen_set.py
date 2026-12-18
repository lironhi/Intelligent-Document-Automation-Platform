"""Builds the "unseen" reference set: 6 new synthetic documents never used to write or tune the prompts.

New suppliers, products, sites and amounts, rendered with the same layouts and scan/photo effects
as the main fixtures. The ground truth comes from the same specification that renders each
document, so a label can only say what is printed. There are no DEMO MODE responses for these
files: the set is meant for LIVE evaluation, and two of the documents are wrapped in .eml files
that can be uploaded in the Email Simulator to show a document the system has never seen.

Run after scripts/generate_fixtures.py (which rewrites fixtures/ground_truth):
    backend/.venv/Scripts/python scripts/generate_unseen_set.py
"""

from __future__ import annotations

import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate_fixtures as gf

UNSEEN_DIR = gf.FIX / "unseen"
DOCS_DIR = UNSEEN_DIR / "documents"
EMAIL_DIR = UNSEEN_DIR / "emails"

d = gf.d

SUPPLIERS = {
    "clean": gf.Supplier(
        "clean", 'ברק חומרי ניקיון בע"מ', gf.tax_id("51733418"), "רח' הסדנאות 9, הרצליה",
        "09-9512277", "billing@barak-clean.example", "noto", "#155e75", "barak-clean.example", "אורית שמעוני",
    ),
    "poultry": gf.Supplier(
        "poultry", 'עוף הגליל המערבי בע"מ', gf.tax_id("51288160"), "אזור תעשייה מילואות",
        "04-9851430", "delivery@galil-poultry.example", "david", "#9a3412", "galil-poultry.example", "סאמר חורי",
    ),
    "dry": gf.Supplier(
        "dry", 'מזון יבש הדרום בע"מ', gf.tax_id("51540226"), "רח' האומן 14, באר שבע",
        "08-6230915", "invoices@darom-food.example", "alef", "#4d7c0f", "darom-food.example", "יעקב אלמוג",
    ),
    "fruit": gf.Supplier(
        "fruit", "משק כהן - פירות ההר", gf.tax_id("03918274"), "מושב עין יעקב",
        "050-6127734", "kohen.farm@mail.example", "alef", "#b45309", "mail.example", "אליהו כהן",
    ),
    "drinks": gf.Supplier(
        "drinks", 'אלון משקאות הפצה בע"מ', gf.tax_id("51466382"), "רח' המסגר 22, ראשון לציון",
        "03-9417760", "ar@alon-drinks.example", "noto", "#1e3a8a", "alon-drinks.example", "גלית רוזן",
    ),
    "negev": gf.Supplier(
        "negev", 'חממות הנגב בע"מ', gf.tax_id("51811249"), "מושב תלמי אליהו",
        "08-9985521", "shipping@negev-greens.example", "david", "#166534", "negev-greens.example", "רפי דהן",
    ),
}

gf.SITES.update(
    {
        "beersheva": ("מתחם סייבר-פארק, באר שבע", "מטבח קומה 2"),
        "petahtikva": ("מגדל אינפיניטי, פתח תקווה", "קפיטריה קומה 12"),
        "ramatgan": ("קמפוס גלובל-ווב, רמת גן", "בר קפה"),
    }
)

L = gf.Line
S = SUPPLIERS
SPECS: list[gf.Spec] = [
    gf.Spec(
        "new_inv_clean_2026_12",
        "invoice",
        "classic",
        S["clean"],
        "C-77412",
        date(2026, 12, 7),
        "beersheva",
        [
            L("C-210", "נוזל ניקוי רצפות 4 ליטר", d(12), "יח'", d("24.90"), discount=d("15.00")),
            L("C-118", "סבון כלים מרוכז 1 ליטר", d(24), "יח'", d("11.50")),
            L("C-405", "שקיות אשפה 100 ליטר", d(30), "גליל", d("18.90"), discount=d("20.00")),
            L("C-512", "כפפות ניטריל M", d(20), "קופסה", d("27.50")),
            L("C-610", "מגבות נייר תעשייתיות", d(16), "גליל", d("32.00")),
            L("C-233", "חומר חיטוי משטחים 5 ליטר", d(6), "יח'", d("46.00")),
        ],
        delivery_date=date(2026, 12, 8),
        po="PO-80311",
        title="חשבונית מס",
        description="Unseen: cleaning-supplies invoice with line discounts, new site (digital PDF).",
    ),
    gf.Spec(
        "new_dn_poultry_2026_12",
        "delivery_note",
        "delivery",
        S["poultry"],
        "MT-20944",
        date(2026, 12, 9),
        "lod",
        [
            L("P-11", "חזה עוף טרי", d(55), 'ק"ג'),
            L("P-14", "כרעיים עוף", d(40), 'ק"ג'),
            L("P-17", "כנפיים", d(25), 'ק"ג'),
            L("P-21", "פרגית מנוקה", d(35), 'ק"ג'),
            L("P-02", "עוף שלם", d(18), "יח'"),
            L("P-30", "כבד עוף", d("8.5"), 'ק"ג'),
        ],
        description="Unseen: poultry delivery note without prices, a single printed date (digital PDF).",
    ),
    gf.Spec(
        "new_inv_drygoods_2026_12_scan",
        "invoice",
        "classic",
        S["dry"],
        "4410-218",
        date(2026, 12, 3),
        "petahtikva",
        [
            L("D-101", 'אורז פרסי 5 ק"ג', d(10), "שק", d("38.50")),
            L("D-140", 'קמח לבן 25 ק"ג', d(4), "שק", d("96.00")),
            L("D-220", "שמן קנולה 18 ליטר", d(6), "פח", d("142.00")),
            L("D-160", 'סוכר לבן 1 ק"ג', d(40), "יח'", d("4.90")),
            L("D-310", 'עדשים כתומות 1 ק"ג', d(20), "יח'", d("9.80")),
            L("D-415", "רסק עגבניות 800 גרם", d(48), "פחית", d("6.40")),
            L("D-505", 'פסטה פנה 3 ק"ג', d(12), "יח'", d("21.00")),
        ],
        doc_discount_pct=Decimal(2),
        output="scan_pdf",
        title="חשבונית מס",
        description="Unseen: dry-goods invoice with a 2% document discount, scanned PDF (no text layer).",
    ),
    gf.Spec(
        "new_inv_fruit_2026_12_photo",
        "invoice",
        "classic",
        S["fruit"],
        "1187",
        date(2026, 12, 10),
        "telaviv",
        [
            L("F-01", "תפוחי עץ פינק ליידי", d(60), 'ק"ג', d("9.90")),
            L("F-05", "בננות", d(45), 'ק"ג', d("7.50")),
            L("F-09", "תפוזים", d(50), 'ק"ג', d("5.20")),
            L("F-12", "אגסים", d(25), 'ק"ג', d("11.40")),
            L("F-20", "ענבים ירוקים", d(15), 'ק"ג', d("16.90")),
        ],
        output="photo_jpg",
        title="חשבונית מס",
        description="Unseen: fruit invoice from a sole trader (עוסק מורשה), phone photo (JPEG).",
    ),
    gf.Spec(
        "new_inv_drinks_2026_12",
        "invoice",
        "modern",
        S["drinks"],
        "AL-2026-5531",
        date(2026, 12, 11),
        "ramatgan",
        [
            L("B-100", "מים מינרליים 1.5 ליטר (שישייה)", d(40), "שישייה", d("13.80")),
            L("B-104", "סודה 1.5 ליטר (שישייה)", d(15), "שישייה", d("12.60")),
            L("B-210", "מיץ תפוזים סחוט 1 ליטר", d(30), "בקבוק", d("14.90")),
            L("B-305", 'קפה טחון 1 ק"ג', d(8), "יח'", d("72.00")),
            L("B-410", "משקה שיבולת שועל 1 ליטר", d(36), "יח'", d("12.20")),
            L("B-512", "תה ירוק 100 שקיקים", d(10), "קופסה", d("24.00")),
        ],
        delivery_date=date(2026, 12, 14),
        po="PO-80427",
        doc_discount_pct=Decimal(3),
        title="חשבונית מס",
        description="Unseen: beverages invoice, modern layout, 3% document discount (digital PDF).",
    ),
    gf.Spec(
        "new_dn_negev_2026_12_photo",
        "delivery_note",
        "delivery",
        S["negev"],
        "TN-6612",
        date(2026, 12, 14),
        "herzliya",
        [
            L("N-01", "עגבניות שרי", d(30), 'ק"ג'),
            L("N-04", "מלפפונים", d(45), 'ק"ג'),
            L("N-07", "פלפל צהוב", d(20), 'ק"ג'),
            L("N-10", "חסה אייסברג", d(40), "יח'"),
            L("N-15", "כוסברה", d(25), "צרור"),
        ],
        output="photo_png",
        description="Unseen: vegetable delivery note, photo (PNG), a single printed date.",
    ),
]


def main() -> None:
    for directory in (DOCS_DIR, EMAIL_DIR):
        directory.mkdir(parents=True, exist_ok=True)
        for old in directory.iterdir():
            if old.is_file():
                old.unlink()
    files: dict[str, tuple[str, bytes]] = {}
    for spec in SPECS:
        name, data = gf.produce_file(spec)
        (DOCS_DIR / name).write_bytes(data)
        files[spec.case_id] = (name, data)
        gf.write_json(
            gf.TRUTH_DIR / f"{spec.case_id}.json",
            {
                "case_id": spec.case_id,
                "file": f"unseen/documents/{name}",
                "description": spec.description,
                "demo_data": True,
                "expected": spec.expected(),
            },
        )
        print(f"  {name:45s} {len(data) / 1024:7.0f} KB  {spec.kind}")

    manifest_path = gf.TRUTH_DIR / "datasets.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["datasets"] = [ds for ds in manifest["datasets"] if ds["key"] != "unseen"] + [
        {
            "key": "unseen",
            "name": "מסמכים חדשים (Unseen) - LIVE בלבד",
            "description": "6 מסמכים שלא שימשו לכתיבת הפרומפטים: ספקים, מוצרים ואתרים חדשים. "
            "אין להם תשובות מדומות, ולכן הם נבדקים במצב LIVE בלבד.",
            "cases": [spec.case_id for spec in SPECS],
        }
    ]
    gf.write_json(manifest_path, manifest)

    def att(case_id: str, filename: str) -> tuple[str, bytes, str, str]:
        name, data = files[case_id]
        ext = name.rsplit(".", 1)[1]
        return filename, data, "application" if ext == "pdf" else "image", {"pdf": "pdf", "jpg": "jpeg"}[ext]

    emails = [
        gf.EmailSpec(
            "u01_barak_clean_invoice",
            "ברק חומרי ניקיון - חשבונית (ספק חדש)",
            "חשבונית PDF מספק שלא הופיע בדוגמאות",
            ["invoice", "pdf", "unseen"],
            S["clean"],
            "חשבונית מס C-77412 - ברק חומרי ניקיון",
            gf.ts(12, 7, 9, 40),
            "שלום רב,\nמצורפת חשבונית מס C-77412 עבור הזמנה PO-80311 לסייבר-פארק באר שבע.\nתודה,",
            [att("new_inv_clean_2026_12", "חשבונית_C-77412.pdf")],
        ),
        gf.EmailSpec(
            "u02_kohen_fruit_photo",
            "משק כהן - צילום חשבונית (ספק חדש)",
            "צילום חשבונית (JPEG) מספק שלא הופיע בדוגמאות",
            ["invoice", "photo", "unseen"],
            S["fruit"],
            "חשבונית 1187",
            gf.ts(12, 10, 7, 5),
            "בוקר טוב,\nמצרף צילום של החשבונית מהאספקה של היום.",
            [att("new_inv_fruit_2026_12_photo", "IMG_20261210_0648.jpg")],
            html=False,
        ),
    ]
    for spec in emails:
        raw = gf.build_email(spec)
        (EMAIL_DIR / f"{spec.key}.eml").write_bytes(raw)
        print(f"  {spec.key}.eml{'':30s} {len(raw) / 1024:7.0f} KB")
    print(f"Generated {len(SPECS)} unseen documents and {len(emails)} emails.")


if __name__ == "__main__":
    main()
