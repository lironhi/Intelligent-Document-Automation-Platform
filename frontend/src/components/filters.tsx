import { X } from "lucide-react";
import { useState } from "react";
import type { AnalyticsQuery } from "../services/api";
import type { FilterOptions } from "../types/api";
import {
  activeFilters,
  cleanQuery,
  detectPeriod,
  DOC_TYPE_OPTIONS,
  FILE_TYPE_OPTIONS,
  PERIOD_OPTIONS,
  periodRange,
  type PeriodKey,
} from "../utils/filters";
import { cx, Select, TextInput } from "./ui";

export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string;
  options: { key: T; label: string }[];
  value: T;
  onChange: (key: T) => void;
}) {
  return (
    <div className="flex min-w-0 max-w-full flex-col gap-1">
      <span className="text-xs font-medium text-muted">{label}</span>
      <div role="radiogroup" aria-label={label} className="flex h-9 max-w-full items-stretch gap-0.5 overflow-x-auto rounded-md border border-line-strong bg-canvas p-0.5">
        {options.map((option) => {
          const selected = option.key === value;
          return (
            <button
              key={option.key}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => onChange(option.key)}
              className={cx(
                "shrink-0 whitespace-nowrap rounded-[5px] px-2.5 text-[13px] transition-colors sm:px-3 sm:text-sm",
                selected ? "bg-surface font-medium text-ink shadow-[0_1px_2px_rgba(16,24,40,0.10)] ring-1 ring-line" : "text-muted hover:text-ink",
              )}
            >
              {option.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/**
 * The ledger filters shared by the dashboard and the Excel export: period, document type, file format,
 * supplier and site. "bar" lays them out in rows for a page; "stacked" fits a dialog.
 */
export function FilterFields({ value, onChange, options, layout = "bar" }: {
  value: AnalyticsQuery;
  onChange: (next: AnalyticsQuery) => void;
  options?: FilterOptions;
  layout?: "bar" | "stacked";
}) {
  const today = new Date();
  const detected = detectPeriod(value, today);
  const [customOpen, setCustomOpen] = useState(detected === "custom");
  // Clearing the dates elsewhere (a chip, "reset") brings the control back to "all".
  const period: PeriodKey = customOpen && detected !== "all" ? "custom" : detected;
  const patch = (next: AnalyticsQuery) => onChange(cleanQuery({ ...value, ...next }));

  const choosePeriod = (key: PeriodKey) => {
    setCustomOpen(key === "custom");
    if (key === "all") patch({ date_from: undefined, date_to: undefined });
    else if (key !== "custom") patch(periodRange(key, today));
    else if (!value.date_from && !value.date_to) patch(periodRange("month", today)); // a starting range to adjust
  };

  const selects = (
    <>
      <Select label="ספק" value={value.supplier ?? ""} onChange={(e) => patch({ supplier: e.target.value })} className={layout === "bar" ? "w-56" : undefined}>
        <option value="">כל הספקים</option>
        {options?.suppliers.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
      </Select>
      <Select label="אתר" value={value.site ?? ""} onChange={(e) => patch({ site: e.target.value })} className={layout === "bar" ? "w-56" : undefined}>
        <option value="">כל האתרים</option>
        {options?.sites.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
      </Select>
    </>
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-x-3 gap-y-3">
        <Segmented label="תקופה (תאריך המסמך)" options={PERIOD_OPTIONS} value={period} onChange={choosePeriod} />
        {period === "custom" && (
          <div className="flex items-end gap-2">
            <TextInput label="מתאריך" type="date" value={value.date_from ?? ""} max={value.date_to} onChange={(e) => patch({ date_from: e.target.value })} className="w-38" />
            <TextInput label="עד תאריך" type="date" value={value.date_to ?? ""} min={value.date_from} onChange={(e) => patch({ date_to: e.target.value })} className="w-38" />
          </div>
        )}
      </div>
      <div className="flex flex-wrap items-end gap-x-3 gap-y-3">
        <Segmented label="סוג מסמך" options={DOC_TYPE_OPTIONS} value={value.document_type ?? ""} onChange={(key) => patch({ document_type: key })} />
        <Segmented label="סוג קובץ" options={FILE_TYPE_OPTIONS} value={value.file_type ?? ""} onChange={(key) => patch({ file_type: key })} />
        {layout === "bar" && selects}
      </div>
      {layout === "stacked" && <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{selects}</div>}
    </div>
  );
}

export function ActiveFilterChips({ value, onChange, options }: {
  value: AnalyticsQuery;
  onChange: (next: AnalyticsQuery) => void;
  options?: FilterOptions;
}) {
  const chips = activeFilters(value, options);
  if (chips.length === 0) return null;
  const clear = (keys: (keyof AnalyticsQuery)[]) => {
    const next = { ...value };
    for (const key of keys) delete next[key];
    onChange(next);
  };
  return (
    <ul className="flex flex-wrap items-center gap-1.5" aria-label="סינונים פעילים">
      {chips.map((chip) => (
        <li key={chip.id} className="inline-flex items-center gap-1 rounded-full bg-brand-soft py-0.5 ps-2.5 pe-1 text-xs text-brand ring-1 ring-inset ring-brand/15">
          <span className="text-brand/70">{chip.field}:</span>
          <span className="font-medium">{chip.value}</span>
          <button
            type="button"
            onClick={() => clear(chip.clear)}
            aria-label={`הסרת הסינון ${chip.field}`}
            className="grid size-4.5 place-items-center rounded-full text-brand/70 hover:bg-brand/10 hover:text-brand"
          >
            <X className="size-3" aria-hidden />
          </button>
        </li>
      ))}
      {chips.length > 1 && (
        <li>
          <button type="button" onClick={() => onChange({})} className="px-1 text-xs text-muted underline-offset-2 hover:text-ink hover:underline">
            ניקוי הכול
          </button>
        </li>
      )}
    </ul>
  );
}
