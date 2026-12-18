import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Database, Download, FileSpreadsheet, ListFilter, type LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { FilterFields } from "../components/filters";
import { Modal } from "../components/Modal";
import { Button, cx, ErrorBanner, Notice } from "../components/ui";
import { api, type AnalyticsQuery } from "../services/api";
import { formatDateTime, formatMoney, formatNumber } from "../utils/format";

type Mode = "extract" | "ledger";

function ModeOption({ mode, current, onSelect, icon: Icon, title, children }: {
  mode: Mode;
  current: Mode;
  onSelect: (mode: Mode) => void;
  icon: LucideIcon;
  title: string;
  children: ReactNode;
}) {
  const selected = mode === current;
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={() => onSelect(mode)}
      className={cx(
        "flex w-full items-start gap-3 rounded-lg border px-3.5 py-3 text-start transition-colors",
        selected ? "border-brand bg-brand-soft/60 ring-1 ring-brand" : "border-line-strong hover:border-brand/40 hover:bg-canvas",
      )}
    >
      <span className={cx("mt-0.5 grid size-4 shrink-0 place-items-center rounded-full border", selected ? "border-brand" : "border-line-strong")} aria-hidden>
        {selected && <span className="size-2 rounded-full bg-brand" />}
      </span>
      <span className="min-w-0">
        <span className="flex items-center gap-1.5 text-sm font-medium text-ink">
          <Icon className="size-4 text-brand" aria-hidden />
          {title}
        </span>
        <span className="mt-0.5 block text-xs text-muted">{children}</span>
      </span>
    </button>
  );
}

function Figure({ value, label, strong }: { value: ReactNode; label: string; strong?: boolean }) {
  return (
    <div>
      <p className={cx("tabular text-ink", strong ? "text-xl font-semibold" : "text-base font-medium")}>{value}</p>
      <p className="text-xs text-muted">{label}</p>
    </div>
  );
}

function documentsLabel(count: number): string {
  return count === 1 ? "מסמך אחד" : `${formatNumber(count)} מסמכים`;
}

/** Excel export: either a filtered extract (new file + Summary sheet) or the cumulative ledger itself. */
export function ExcelExportDialog({ initial, onClose }: { initial: AnalyticsQuery; onClose: () => void }) {
  const [mode, setMode] = useState<Mode>("extract");
  const [filters, setFilters] = useState<AnalyticsQuery>(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const options = useQuery({ queryKey: ["analytics", "filters"], queryFn: api.filterOptions });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const preview = useQuery({
    queryKey: ["analytics", "summary", filters],
    queryFn: () => api.summary(filters),
    placeholderData: keepPreviousData,
  });
  const workbook = health.data?.workbook;
  const matching = preview.data?.documents ?? 0;
  const ledgerDocuments = workbook?.documents ?? 0;
  const canDownload = mode === "extract" ? Boolean(preview.data) && matching > 0 : Boolean(workbook?.exists);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await (mode === "extract" ? api.downloadExtract(filters) : api.downloadLedger());
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title="ייצוא לאקסל"
      description="בחרו אילו מסמכים ייכללו בקובץ. הקובץ המצטבר עצמו אינו משתנה."
      icon={FileSpreadsheet}
      onClose={onClose}
      dismissable={!busy}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={busy}>ביטול</Button>
          <Button variant="primary" icon={Download} loading={busy} disabled={!canDownload} onClick={submit}>
            {mode === "extract" ? (preview.data ? `הורדת ${documentsLabel(matching)}` : "הורדה") : "הורדת הקובץ המלא"}
          </Button>
        </>
      }
    >
      <div role="radiogroup" aria-label="סוג הייצוא" className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <ModeOption mode="extract" current={mode} onSelect={setMode} icon={ListFilter} title="ייצוא מסונן">
          רק המסמכים שתואמים לסינון, עם גיליון סיכום
        </ModeOption>
        <ModeOption mode="ledger" current={mode} onSelect={setMode} icon={Database} title="הקובץ המצטבר המלא">
          {documentsLabel(ledgerDocuments)}, כפי שהוא · מקור האמת
        </ModeOption>
      </div>

      {mode === "extract" ? (
        <>
          <FilterFields value={filters} onChange={setFilters} options={options.data} layout="stacked" />
          <div className={cx("rounded-lg border border-line bg-canvas/70 px-4 py-3 transition-opacity", preview.isFetching && "opacity-60")}>
            <p className="text-xs font-medium text-muted">הקובץ יכלול</p>
            {preview.data && (
              <div className="mt-1.5 flex flex-wrap items-end gap-x-7 gap-y-2">
                <Figure value={formatNumber(preview.data.documents)} label="מסמכים" strong />
                <Figure value={formatNumber(preview.data.invoices)} label="חשבוניות" />
                <Figure value={formatNumber(preview.data.delivery_notes)} label="תעודות משלוח" />
                {preview.data.invoices > 0 && <Figure value={formatMoney(preview.data.total_spend)} label='הוצאות (חשבוניות, כולל מע"מ)' />}
              </div>
            )}
            <p className="mt-2 text-xs text-faint">
              גיליונות: <span className="ltr">Summary</span> (הסינון והסיכומים) · <span className="ltr">Documents</span> · <span className="ltr">DocumentLines</span>
            </p>
          </div>
          {preview.data && matching === 0 && <Notice tone="warning" title="אין מסמכים שתואמים לסינון">שנו את התקופה או את הסינון.</Notice>}
        </>
      ) : (
        <div className="rounded-lg border border-line bg-canvas/70 px-4 py-3 text-sm text-muted">
          {workbook?.exists ? (
            <>
              <span className="ltr font-medium text-ink">{workbook.filename}</span> — הקובץ המצטבר כפי שהוא, עם כל המסמכים שנקלטו
              ({formatNumber(workbook.documents ?? 0)} מסמכים, {formatNumber(workbook.lines ?? 0)} שורות מוצרים).
              {workbook.modified_at && <> עודכן לאחרונה {formatDateTime(workbook.modified_at)}.</>}
            </>
          ) : (
            "קובץ האקסל ייווצר עם המסמך הראשון שיירשם."
          )}
        </div>
      )}
      {error !== null && <ErrorBanner error={error} title="ההורדה נכשלה" />}
    </Modal>
  );
}
