import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCheck, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { FIELD_GROUPS } from "../components/document";
import { IssueList } from "../components/document";
import { Button, cx, ErrorBanner, Notice } from "../components/ui";
import { ApiError, api } from "../services/api";
import type { ExtractedData, LineItem, ValidationIssue } from "../types/api";
import { FIELD_LABELS } from "../utils/labels";

const NUMERIC = new Set(["subtotal", "discount", "vat_rate", "vat_amount", "total_amount", "quantity", "unit_price", "line_total"]);
// Sized so that every column, including the line total, is visible at 1440px next to the document preview.
const LINE_COLUMNS: { key: keyof LineItem; label: string; minWidth: number }[] = [
  { key: "product_code", label: 'מק"ט', minWidth: 64 },
  { key: "product_name", label: "מוצר", minWidth: 130 },
  { key: "quantity", label: "כמות", minWidth: 60 },
  { key: "unit_of_measure", label: "יחידה", minWidth: 52 },
  { key: "unit_price", label: "מחיר", minWidth: 76 },
  { key: "discount", label: "הנחה", minWidth: 56 },
  { key: "line_total", label: 'סה"כ', minWidth: 84 },
];

function emptyLine(lineNumber: number): LineItem {
  return {
    line_number: lineNumber,
    product_name: null,
    product_code: null,
    description: null,
    quantity: null,
    unit_of_measure: null,
    unit_price: null,
    discount: null,
    line_total: null,
    vat_rate: null,
  };
}

function cellValue(value: string | number | null): string {
  return value === null || value === undefined ? "" : String(value);
}

export function ReviewForm({ documentId, initial, issues }: { documentId: number; initial: ExtractedData; issues: ValidationIssue[] }) {
  const queryClient = useQueryClient();
  const [data, setData] = useState<ExtractedData>(() => structuredClone(initial));
  const [note, setNote] = useState("");
  const [acceptWithErrors, setAcceptWithErrors] = useState(false);
  const [serverIssues, setServerIssues] = useState<ValidationIssue[] | null>(null);
  const flagged = new Set(issues.filter((i) => i.severity === "error" && i.field).map((i) => i.field as string));

  const approve = useMutation({
    mutationFn: () => api.reviewDocument(documentId, data, note, acceptWithErrors),
    onSuccess: () => {
      setServerIssues(null);
      void queryClient.invalidateQueries();
    },
    onError: (error) => {
      if (error instanceof ApiError && Array.isArray(error.details.issues)) {
        setServerIssues(error.details.issues as ValidationIssue[]);
      }
    },
  });

  const setField = (field: keyof ExtractedData, value: string) =>
    setData((current) => ({ ...current, [field]: value.trim() === "" ? null : value }));
  const setLine = (index: number, field: keyof LineItem, value: string) =>
    setData((current) => ({
      ...current,
      line_items: current.line_items.map((line, i) => (i === index ? { ...line, [field]: value.trim() === "" ? null : value } : line)),
    }));

  return (
    <div className="space-y-5">
      <Notice tone="warning" title="תיקון ואישור ידני">
        תקנו את השדות לפי המסמך המקורי (מוצג לצד הטופס). לפני שמירה הנתונים עוברים שוב את כל בדיקות האימות; רק לאחר מכן הם
        נרשמים בקובץ האקסל.
      </Notice>
      {FIELD_GROUPS.map((group) => (
        <fieldset key={group.title} className="min-w-0">
          <legend className="mb-2 text-xs font-semibold text-faint">{group.title}</legend>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {group.fields.map((field) =>
              field === "document_type" ? (
                <label key={field} className="flex flex-col gap-1 text-xs font-medium text-muted">
                  {FIELD_LABELS[field]}
                  <select
                    value={data.document_type}
                    onChange={(event) => setData({ ...data, document_type: event.target.value as ExtractedData["document_type"] })}
                    className="h-9 rounded-md border border-line-strong bg-surface px-2 text-sm text-ink"
                  >
                    <option value="invoice">חשבונית</option>
                    <option value="delivery_note">תעודת משלוח</option>
                  </select>
                </label>
              ) : (
                <label key={field} className="flex flex-col gap-1 text-xs font-medium text-muted">
                  {FIELD_LABELS[field] ?? field}
                  <input
                    value={cellValue(data[field] as string | null)}
                    onChange={(event) => setField(field, event.target.value)}
                    dir={NUMERIC.has(field) || field.endsWith("_date") || field.endsWith("tax_id") ? "ltr" : "auto"}
                    placeholder={field.endsWith("_date") ? "YYYY-MM-DD" : ""}
                    className={cx(
                      "h-9 rounded-md border bg-surface px-2.5 text-sm text-ink",
                      flagged.has(field) ? "border-red-400 bg-red-50" : "border-line-strong",
                    )}
                  />
                </label>
              ),
            )}
          </div>
        </fieldset>
      ))}

      <fieldset className="min-w-0">
        <legend className="mb-2 text-xs font-semibold text-faint">שורות מוצרים</legend>
        <div className="overflow-x-auto rounded-md border border-line">
          <table className="w-full text-sm">
            <thead className="bg-canvas text-xs text-muted">
              <tr>
                <th className="px-2 py-2 text-right font-medium">#</th>
                {LINE_COLUMNS.map((c) => <th key={c.key} className="px-2 py-2 text-right font-medium">{c.label}</th>)}
                <th className="px-2 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.line_items.map((line, index) => {
                const lineFlagged = issues.some((i) => i.severity === "error" && i.field?.startsWith(`line_items[${index + 1}]`));
                return (
                  <tr key={index} className={lineFlagged ? "bg-red-50" : undefined}>
                    <td className="px-2 py-1 text-faint tabular">{index + 1}</td>
                    {LINE_COLUMNS.map((column) => (
                      <td key={column.key} className="px-1 py-1">
                        <input
                          aria-label={`${column.label} שורה ${index + 1}`}
                          value={cellValue(line[column.key])}
                          onChange={(event) => setLine(index, column.key, event.target.value)}
                          dir={NUMERIC.has(column.key) ? "ltr" : "auto"}
                          style={{ minWidth: column.minWidth }}
                          className="h-8 w-full rounded border border-line-strong bg-surface px-1.5 text-sm tabular"
                        />
                      </td>
                    ))}
                    <td className="px-1 py-1">
                      <Button
                        variant="ghost"
                        icon={Trash2}
                        aria-label={`מחיקת שורה ${index + 1}`}
                        onClick={() => setData({ ...data, line_items: data.line_items.filter((_, i) => i !== index) })}
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <Button
          variant="ghost"
          icon={Plus}
          className="mt-2"
          onClick={() => setData({ ...data, line_items: [...data.line_items, emptyLine(data.line_items.length + 1)] })}
        >
          הוספת שורה
        </Button>
      </fieldset>

      <div className="space-y-3 rounded-md border border-line bg-canvas/50 p-4">
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">
          הערת בודק (נשמרת בהיסטוריה ובאקסל)
          <textarea
            value={note}
            onChange={(event) => setNote(event.target.value)}
            rows={2}
            className="rounded-md border border-line-strong bg-surface p-2 text-sm text-ink"
            placeholder="למשל: הכמות תוקנה לפי צילום החשבונית"
          />
        </label>
        <label className="flex items-start gap-2 text-sm text-ink">
          <input type="checkbox" checked={acceptWithErrors} onChange={(e) => setAcceptWithErrors(e.target.checked)} className="mt-1" />
          <span>
            אישור חריג: לרשום את המסמך כפי שהודפס גם אם נותרו בעיות חוסמות (למשל סכום שגוי מצד הספק).
            <span className="block text-xs text-muted">נדרשת הערת בודק. הרישום באקסל יסומן "אושר ידנית (חריגה)".</span>
          </span>
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" icon={CheckCheck} loading={approve.isPending} onClick={() => approve.mutate()}>
            אימות ורישום באקסל
          </Button>
          <Button variant="ghost" onClick={() => setData(structuredClone(initial))}>שחזור הערכים המקוריים</Button>
        </div>
      </div>
      {approve.isError && !serverIssues && <ErrorBanner error={approve.error} />}
      {serverIssues && (
        <div className="space-y-2">
          <p className="text-sm font-medium text-red-900">הנתונים המתוקנים עדיין לא עוברים את האימות:</p>
          <IssueList issues={serverIssues.filter((i) => i.severity !== "info")} />
        </div>
      )}
      {approve.isSuccess && <Notice tone="success" title="המסמך אושר ונרשם בקובץ האקסל" />}
    </div>
  );
}
