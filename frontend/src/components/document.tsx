import { CheckCircle2, CircleDot, FileQuestion, Info, AlertTriangle, XCircle } from "lucide-react";
import { useState } from "react";
import type { DocumentMetadata, ExtractedData, ProcessingEvent, ValidationIssue } from "../types/api";
import { formatDate, formatDateTime, formatDuration, formatMoney, formatNumber } from "../utils/format";
import { DOC_TYPE_LABELS, FIELD_LABELS, providerLabel, STEP_LABELS } from "../utils/labels";
import { cx, EmptyState, SEVERITY_STYLES } from "./ui";

const MONEY_FIELDS = new Set(["subtotal", "discount", "vat_amount", "total_amount"]);
const DATE_FIELDS = new Set(["document_date", "delivery_date"]);
const LTR_FIELDS = new Set(["document_number", "supplier_tax_id", "customer_tax_id", "purchase_order_number", "currency"]);

export const FIELD_GROUPS: { title: string; fields: (keyof ExtractedData)[] }[] = [
  { title: "פרטי מסמך", fields: ["document_type", "document_number", "document_date", "delivery_date", "purchase_order_number"] },
  { title: "ספק ולקוח", fields: ["supplier_name", "supplier_tax_id", "customer_name", "customer_tax_id"] },
  { title: "יעד", fields: ["target_site", "target_kitchen"] },
  { title: "סכומים", fields: ["currency", "subtotal", "discount", "vat_rate", "vat_amount", "total_amount"] },
];

export function displayValue(field: string, value: unknown, currency: string | null = "ILS"): string {
  if (value === null || value === undefined || value === "") return "—";
  if (field === "document_type") return DOC_TYPE_LABELS[value as keyof typeof DOC_TYPE_LABELS] ?? String(value);
  if (MONEY_FIELDS.has(field) || field === "unit_price" || field === "line_total") return formatMoney(String(value), currency);
  if (DATE_FIELDS.has(field)) return formatDate(String(value));
  if (field === "vat_rate") return `${formatNumber(String(value))}%`;
  if (field === "quantity") return formatNumber(String(value));
  return String(value);
}

export function FieldsGrid({ data, issues = [] }: { data: ExtractedData; issues?: ValidationIssue[] }) {
  const flagged = new Map(issues.filter((i) => i.field).map((i) => [i.field as string, i.severity]));
  return (
    <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
      {FIELD_GROUPS.map((group) => (
        <div key={group.title}>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-faint">{group.title}</h3>
          <dl className="divide-y divide-line rounded-md border border-line">
            {group.fields.map((field) => {
              const severity = flagged.get(field);
              const value = data[field];
              return (
                <div key={field} className={cx("flex items-start justify-between gap-3 px-3 py-2 text-sm", severity === "error" && "bg-red-50", severity === "warning" && "bg-amber-50/60")}>
                  <dt className="shrink-0 text-muted">{FIELD_LABELS[field] ?? field}</dt>
                  <dd className={cx("text-left font-medium text-ink tabular", value === null && "font-normal text-faint", LTR_FIELDS.has(field) && "ltr")}>
                    {displayValue(field, value, data.currency)}
                  </dd>
                </div>
              );
            })}
          </dl>
        </div>
      ))}
    </div>
  );
}

export function LineItemsTable({ data }: { data: ExtractedData }) {
  const lines = data.line_items;
  if (lines.length === 0) return <EmptyState icon={FileQuestion} title="לא זוהו שורות מוצרים" />;
  const hasPrices = lines.some((l) => l.unit_price !== null || l.line_total !== null);
  const hasDiscount = lines.some((l) => l.discount !== null);
  return (
    <div className="overflow-x-auto rounded-md border border-line">
      <table className="w-full text-sm">
        <thead className="bg-canvas text-xs text-muted">
          <tr>
            <th className="px-3 py-2 text-right font-medium">#</th>
            <th className="px-3 py-2 text-right font-medium">מק"ט</th>
            <th className="px-3 py-2 text-right font-medium">מוצר</th>
            <th className="px-3 py-2 text-left font-medium">כמות</th>
            <th className="px-3 py-2 text-right font-medium">יחידה</th>
            {hasPrices && <th className="px-3 py-2 text-left font-medium">מחיר יחידה</th>}
            {hasDiscount && <th className="px-3 py-2 text-left font-medium">הנחה</th>}
            {hasPrices && <th className="px-3 py-2 text-left font-medium">סה"כ</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {lines.map((line, index) => (
            <tr key={index} className="hover:bg-canvas/60">
              <td className="px-3 py-1.5 text-faint tabular">{line.line_number ?? index + 1}</td>
              <td className="px-3 py-1.5 text-muted"><span className="ltr">{line.product_code ?? "—"}</span></td>
              <td className="px-3 py-1.5 text-ink">{line.product_name ?? "—"}</td>
              <td className="px-3 py-1.5 text-left tabular">{formatNumber(line.quantity)}</td>
              <td className="px-3 py-1.5 text-muted">{line.unit_of_measure ?? "—"}</td>
              {hasPrices && <td className="px-3 py-1.5 text-left tabular">{formatMoney(line.unit_price, data.currency)}</td>}
              {hasDiscount && <td className="px-3 py-1.5 text-left tabular">{line.discount ? formatMoney(line.discount, data.currency) : "—"}</td>}
              {hasPrices && <td className="px-3 py-1.5 text-left font-medium tabular">{formatMoney(line.line_total, data.currency)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function IssueList({ issues }: { issues: ValidationIssue[] }) {
  if (issues.length === 0) {
    return (
      <div className="flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
        <CheckCircle2 className="size-4" aria-hidden /> כל בדיקות האימות עברו בהצלחה
      </div>
    );
  }
  const order = { error: 0, warning: 1, info: 2 };
  return (
    <ul className="space-y-2">
      {[...issues].sort((a, b) => order[a.severity] - order[b.severity]).map((issue, index) => {
        const style = SEVERITY_STYLES[issue.severity];
        const Icon = style.icon;
        return (
          <li key={index} className={cx("flex gap-2.5 rounded-md border px-3 py-2 text-sm", style.className)}>
            <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
            <div className="min-w-0">
              <span className="me-2 text-xs font-semibold">{style.label}</span>
              <span>{issue.message}</span>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

const EVENT_ICONS = { ok: CheckCircle2, info: Info, warning: AlertTriangle, error: XCircle } as const;
const EVENT_COLORS = { ok: "text-emerald-700", info: "text-sky-700", warning: "text-amber-700", error: "text-red-700" } as const;

export function EventTimeline({ events }: { events: ProcessingEvent[] }) {
  if (events.length === 0) return <p className="text-sm text-muted">אין אירועים</p>;
  return (
    <ol className="relative space-y-3 border-s border-line ps-5">
      {events.map((event, index) => {
        const Icon = EVENT_ICONS[event.status] ?? CircleDot;
        return (
          <li key={event.id ?? index} className="relative">
            <span className="absolute -start-[29px] top-0.5 rounded-full bg-surface">
              <Icon className={cx("size-4", EVENT_COLORS[event.status])} aria-hidden />
            </span>
            <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
              <span className="font-medium text-ink">{STEP_LABELS[event.step] ?? event.step}</span>
              {event.duration_ms !== null && <span className="text-xs text-faint tabular">{formatDuration(event.duration_ms)}</span>}
              {event.created_at && <span className="text-xs text-faint">{formatDateTime(event.created_at)}</span>}
            </div>
            <p className="text-sm text-muted [overflow-wrap:anywhere]">{event.message}</p>
          </li>
        );
      })}
    </ol>
  );
}

/** Error codes meaning the file itself could not be opened: the browser viewer would only show its own error. */
export const UNREADABLE_FILE_CODES = new Set([
  "empty_file",
  "unsupported_content",
  "pdf_unreadable",
  "pdf_encrypted",
  "pdf_empty",
  "pdf_render_failed",
  "image_unreadable",
]);

export function DocumentPreview({ url, mediaType, title, unreadable = false }: { url: string; mediaType: string | null; title: string; unreadable?: boolean }) {
  if (unreadable) {
    return (
      <EmptyState icon={AlertTriangle} title="לא ניתן להציג את הקובץ">
        הקובץ פגום, ריק או מוגן בסיסמה ולכן לא נפתח לתצוגה. ניתן להוריד אותו בכפתור "המסמך המקורי".
      </EmptyState>
    );
  }
  if (mediaType === "application/pdf") {
    return <iframe title={title} src={url} className="h-[72vh] min-h-[480px] w-full rounded-md border border-line bg-canvas" />;
  }
  if (mediaType?.startsWith("image/")) {
    return (
      <div className="max-h-[72vh] overflow-auto rounded-md border border-line bg-canvas p-2">
        <img src={url} alt={title} className="mx-auto max-w-full" />
      </div>
    );
  }
  return <EmptyState icon={FileQuestion} title="אין תצוגה מקדימה לסוג קובץ זה" />;
}

export function MetadataList({ metadata }: { metadata: DocumentMetadata }) {
  const strategy: Record<string, string> = {
    text_and_images: "שכבת טקסט + תמונות עמודים",
    images_only: "תמונות עמודים בלבד (סריקה / צילום)",
  };
  const rows: [string, React.ReactNode][] = [
    [
      "מקור התשובה",
      metadata.simulated ? (
        "סימולציה (DEMO) — לא מודל חי"
      ) : metadata.provider ? (
        <>
          {providerLabel(metadata.provider)} · <span className="ltr inline-block whitespace-nowrap">{metadata.model}</span>
        </>
      ) : (
        "—"
      ),
    ],
    ["גרסת פרומפט", metadata.prompt_label ?? "—"],
    ["קלט למודל", metadata.input_strategy ? strategy[metadata.input_strategy] ?? metadata.input_strategy : "—"],
    ["זמן עיבוד כולל", formatDuration(metadata.duration_ms)],
    ["זמן מודל", formatDuration(metadata.llm_duration_ms)],
    ["טוקנים (קלט / פלט)", metadata.input_tokens !== null ? `${formatNumber(metadata.input_tokens)} / ${formatNumber(metadata.output_tokens)}` : "—"],
    [
      metadata.provider === "gemini" ? "עלות משוערת (מחירון בתשלום)" : "עלות משוערת",
      metadata.estimated_cost_usd ? (
        <span title={metadata.provider === "gemini" ? "לפי המחיר הרשמי במסלול בתשלום. בקשות במסלול החינמי אינן מחויבות." : undefined}>
          ${Number(metadata.estimated_cost_usd).toFixed(4)}
        </span>
      ) : (
        "—"
      ),
    ],
  ];
  return (
    <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-3 border-b border-line/70 pb-1.5">
          <dt className="text-muted">{label}</dt>
          <dd className="text-left font-medium text-ink tabular">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function JsonView({ value }: { value: unknown }) {
  const [copied, setCopied] = useState(false);
  const text = JSON.stringify(value, null, 2);
  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => {
          void navigator.clipboard?.writeText(text).then(() => setCopied(true));
          window.setTimeout(() => setCopied(false), 1500);
        }}
        className="absolute end-2 top-2 rounded border border-line bg-surface px-2 py-0.5 text-xs text-muted hover:text-ink"
      >
        {copied ? "הועתק" : "העתקה"}
      </button>
      <pre dir="ltr" className="max-h-[60vh] overflow-auto rounded-md border border-line bg-[#0f1720] p-4 text-left font-mono text-xs leading-relaxed text-slate-100">
        {text}
      </pre>
    </div>
  );
}
