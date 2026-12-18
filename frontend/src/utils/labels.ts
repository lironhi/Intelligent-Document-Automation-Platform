import type { DocumentStatus, DocumentType, Outcome } from "../types/api";

/** AI providers as shown to finance users (the technical model id is shown next to them). */
export const PROVIDER_LABELS: Record<string, string> = {
  gemini: "Google Gemini",
  anthropic: "Anthropic Claude",
  "demo-fixtures": "DEMO (תשובות מדומות)",
};

export function providerLabel(provider: string | null | undefined): string {
  return provider ? (PROVIDER_LABELS[provider] ?? provider) : "—";
}

export const STATUS_LABELS: Record<DocumentStatus, string> = {
  RECEIVED: "התקבל",
  PROCESSING: "בעיבוד",
  EXTRACTED: "חולץ",
  VALIDATED: "אומת",
  COMPLETED: "נקלט לאקסל",
  NEEDS_REVIEW: "דורש בדיקה",
  DUPLICATE: "כפול",
  UNSUPPORTED: "לא נתמך",
  FAILED: "נכשל",
};

export const STATUS_HELP: Record<DocumentStatus, string> = {
  RECEIVED: "הקובץ התקבל וממתין לעיבוד",
  PROCESSING: "המסמך בעיבוד",
  EXTRACTED: "הנתונים חולצו, מתבצע אימות",
  VALIDATED: "הנתונים אומתו, נרשמים באקסל",
  COMPLETED: "הנתונים אומתו ונוספו לקובץ האקסל",
  NEEDS_REVIEW: "נמצאו בעיות שמונעות קליטה אוטומטית — נדרש אישור ידני",
  DUPLICATE: "המסמך כבר התקבל בעבר ולא נרשם שוב",
  UNSUPPORTED: "הקובץ אינו חשבונית או תעודת משלוח",
  FAILED: "העיבוד נכשל — ניתן לנסות שוב",
};

export const DOC_TYPE_LABELS: Record<DocumentType, string> = {
  invoice: "חשבונית",
  delivery_note: "תעודת משלוח",
  unknown: "לא מזוהה",
};

export const FIELD_LABELS: Record<string, string> = {
  document_type: "סוג מסמך",
  document_number: "מספר מסמך",
  supplier_name: "ספק",
  supplier_tax_id: "ח.פ. ספק",
  customer_name: "לקוח",
  customer_tax_id: "ח.פ. לקוח",
  document_date: "תאריך מסמך",
  delivery_date: "תאריך אספקה",
  purchase_order_number: "הזמנת רכש",
  target_site: "אתר",
  target_kitchen: "מטבח",
  currency: "מטבע",
  subtotal: 'סה"כ לפני מע"מ',
  discount: "הנחה",
  vat_rate: 'שיעור מע"מ',
  vat_amount: 'מע"מ',
  total_amount: 'סה"כ לתשלום',
  product_name: "מוצר",
  product_code: 'מק"ט',
  description: "תיאור",
  quantity: "כמות",
  unit_of_measure: "יחידה",
  unit_price: "מחיר יחידה",
  line_total: 'סה"כ שורה',
};

export const OUTCOME_LABELS: Record<Outcome, string> = {
  correct: "תקין",
  incorrect: "שגוי",
  missing: "חסר",
  unexpected: "עודף",
};

export const STEP_LABELS: Record<string, string> = {
  received: "קבלה",
  duplicate_check: "בדיקת כפילות",
  file_validation: "בדיקת קובץ",
  preprocessing: "עיבוד מקדים",
  ai_extraction: "חילוץ AI",
  classification: "סיווג",
  validation: "אימות",
  excel: "אקסל",
  review: "בדיקה ידנית",
  retry: "ניסיון חוזר",
  startup: "הפעלה",
  pipeline: "תהליך",
};

/** Plain-language explanations for error codes, shown above the technical message. */
export const ERROR_EXPLANATIONS: Record<string, string> = {
  pdf_unreadable: "קובץ ה-PDF פגום ולא ניתן לקריאה. יש לבקש מהספק לשלוח אותו שוב.",
  pdf_encrypted: "קובץ ה-PDF מוגן בסיסמה. יש לבקש מהספק עותק ללא סיסמה.",
  pdf_too_many_pages: "למסמך יש יותר עמודים מהמותר בהגדרות המערכת.",
  image_unreadable: "קובץ התמונה פגום ולא ניתן לקריאה.",
  ai_provider_timeout: "שירות הבינה המלאכותית לא הגיב בזמן. ניתן לנסות שוב.",
  ai_provider_unavailable: "שירות הבינה המלאכותית אינו זמין כרגע. ניתן לנסות שוב בעוד מספר דקות.",
  ai_provider_auth: "מפתח הגישה לשירות הבינה המלאכותית שגוי או חסר. יש לפנות למנהל המערכת.",
  missing_api_key: "מצב LIVE מוגדר ללא מפתח API של ספק ה-AI (ברירת המחדל: GEMINI_API_KEY). יש להגדיר מפתח אישי או לעבור למצב DEMO.",
  ai_rate_limited: "ספק ה-AI מגביל כרגע את קצב הבקשות (מגבלה לדקה). ניתן לנסות שוב בעוד דקה.",
  ai_quota_exhausted:
    "המכסה היומית של ספק ה-AI נוצלה (במסלול החינמי של Gemini היא מתאפסת בחצות לפי שעון החוף המערבי בארה\"ב). המערכת אינה עוברת אוטומטית למודל או לספק אחר.",
  ai_schema_violation: "תשובת המודל לא עמדה במבנה הנתונים הנדרש, ולכן לא נשמרה.",
  ai_invalid_response: "תשובת המודל לא הייתה תקינה.",
  ai_refusal: "המודל סירב לעבד את המסמך.",
  demo_unknown_document: "במצב הדגמה ניתן לעבד רק את מסמכי הדוגמה המצורפים. לעיבוד מסמכים אחרים יש להפעיל מצב LIVE.",
  not_invoice_or_delivery_note: "המסמך אינו חשבונית או תעודת משלוח (למשל עלון פרסומי או מחירון).",
  workbook_locked: "קובץ האקסל פתוח בתוכנה אחרת. יש לסגור אותו ולנסות שוב.",
  document_busy: "חלק מהמסמכים עדיין בעיבוד. ניתן למחוק אותם כשהעיבוד יסתיים.",
  workbook_unreadable: "קובץ האקסל פגום. יש לשחזר אותו מעותק הגיבוי (.bak).",
  workbook_structure: "מבנה קובץ האקסל שונה (עמודה חסרה). יש לשחזר את שורת הכותרות.",
  interrupted: "העיבוד הופסק בגלל הפעלה מחדש של השרת. ניתן לנסות שוב.",
  unsupported_content: "סוג הקובץ אינו נתמך. נתמכים PDF, PNG ו-JPEG בלבד.",
  file_too_large: "הקובץ גדול מהמותר.",
  malformed_email: "הקובץ אינו הודעת דוא\"ל תקינה בפורמט .eml.",
  network_error: "השרת אינו זמין. ודאו שהשירות פועל ונסו שוב.",
};

export function explainError(code: string | null | undefined): string | null {
  return code ? (ERROR_EXPLANATIONS[code] ?? null) : null;
}
