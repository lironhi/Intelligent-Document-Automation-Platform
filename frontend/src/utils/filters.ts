import type { AnalyticsQuery } from "../services/api";
import type { FilterOptions } from "../types/api";
import { formatDate } from "./format";

export type PeriodKey = "all" | "month" | "quarter" | "year" | "custom";
type PresetKey = "month" | "quarter" | "year";

export const PERIOD_OPTIONS: { key: PeriodKey; label: string }[] = [
  { key: "all", label: "הכול" },
  { key: "month", label: "החודש" },
  { key: "quarter", label: "3 חודשים" },
  { key: "year", label: "השנה" },
  { key: "custom", label: "טווח תאריכים" },
];

export const DOC_TYPE_OPTIONS: { key: string; label: string }[] = [
  { key: "", label: "הכול" },
  { key: "invoice", label: "חשבוניות" },
  { key: "delivery_note", label: "תעודות משלוח" },
];

export const FILE_TYPE_OPTIONS: { key: string; label: string }[] = [
  { key: "", label: "הכול" },
  { key: "pdf", label: "PDF" },
  { key: "image", label: "תמונות" },
];

/** Local calendar date as YYYY-MM-DD (toISOString would shift it to UTC). */
export function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Whole calendar periods: this month, this month and the two before it, this year. */
export function periodRange(key: PresetKey, today: Date): { date_from: string; date_to: string } {
  const year = today.getFullYear();
  const month = today.getMonth();
  if (key === "year") return { date_from: isoDate(new Date(year, 0, 1)), date_to: isoDate(new Date(year, 11, 31)) };
  const start = key === "month" ? new Date(year, month, 1) : new Date(year, month - 2, 1);
  return { date_from: isoDate(start), date_to: isoDate(new Date(year, month + 1, 0)) };
}

export function detectPeriod(q: AnalyticsQuery, today: Date): PeriodKey {
  if (!q.date_from && !q.date_to) return "all";
  for (const key of ["month", "quarter", "year"] as const) {
    const range = periodRange(key, today);
    if (range.date_from === q.date_from && range.date_to === q.date_to) return key;
  }
  return "custom";
}

export function periodText(q: AnalyticsQuery): string {
  if (q.date_from && q.date_to) return `${formatDate(q.date_from)} – ${formatDate(q.date_to)}`;
  if (q.date_from) return `מ-${formatDate(q.date_from)}`;
  if (q.date_to) return `עד ${formatDate(q.date_to)}`;
  return "כל התקופה";
}

/** Drops empty values so that "all" never reaches the API as an empty parameter. */
export function cleanQuery(q: AnalyticsQuery): AnalyticsQuery {
  return Object.fromEntries(Object.entries(q).filter(([, v]) => Boolean(v))) as AnalyticsQuery;
}

export interface ActiveFilter {
  id: string;
  field: string;
  value: string;
  clear: (keyof AnalyticsQuery)[];
}

export function activeFilters(q: AnalyticsQuery, options?: FilterOptions): ActiveFilter[] {
  const label = (list: { key: string; label: string }[] | undefined, key: string) => list?.find((o) => o.key === key)?.label ?? key;
  const out: ActiveFilter[] = [];
  if (q.date_from || q.date_to) out.push({ id: "period", field: "תקופה", value: periodText(q), clear: ["date_from", "date_to"] });
  if (q.document_type) out.push({ id: "type", field: "סוג מסמך", value: label(DOC_TYPE_OPTIONS, q.document_type), clear: ["document_type"] });
  if (q.file_type) out.push({ id: "file", field: "סוג קובץ", value: label(FILE_TYPE_OPTIONS, q.file_type), clear: ["file_type"] });
  if (q.supplier) out.push({ id: "supplier", field: "ספק", value: label(options?.suppliers, q.supplier), clear: ["supplier"] });
  if (q.site) out.push({ id: "site", field: "אתר", value: label(options?.sites, q.site), clear: ["site"] });
  return out;
}
