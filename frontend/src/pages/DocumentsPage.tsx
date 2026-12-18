import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, FileText, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Button, Card, cx, EmptyState, ErrorBanner, Notice, PageHeader, Select, Spinner, StatusBadge } from "../components/ui";
import { DeleteDocumentsDialog } from "../features/DeleteDocumentsDialog";
import { api } from "../services/api";
import type { DeleteResult, DocumentStatus, DocumentSummary } from "../types/api";
import { formatDate, formatDateTime, formatMoney } from "../utils/format";
import { DOC_TYPE_LABELS, explainError, STATUS_LABELS } from "../utils/labels";

function deletionSummary(result: DeleteResult): string {
  const rows = result.excel_rows_removed;
  const emails = result.emails_deleted;
  const excel = rows === 0 ? "לא הוסרו שורות מקובץ האקסל." : rows === 1 ? "שורה אחת הוסרה מקובץ האקסל." : `${rows} שורות הוסרו מקובץ האקסל.`;
  const mail =
    emails === 0 ? "" : emails === 1 ? ' הודעת הדוא"ל נמחקה ואפשר לשלוח אותה שוב.' : ` ${emails} הודעות דוא"ל נמחקו ואפשר לשלוח אותן שוב.`;
  return excel + mail;
}

const STATUS_FILTERS: (DocumentStatus | "ALL")[] = ["ALL", "COMPLETED", "NEEDS_REVIEW", "FAILED", "DUPLICATE", "UNSUPPORTED"];
const IN_FLIGHT = new Set<DocumentStatus>(["RECEIVED", "PROCESSING", "EXTRACTED", "VALIDATED"]);

type SortKey = "created_at" | "document_date" | "supplier_name" | "total_amount" | "status" | "original_filename";

export function DocumentsPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") as DocumentStatus | null) ?? "ALL";
  const [query, setQuery] = useState(params.get("q") ?? "");
  const [docType, setDocType] = useState("");
  const [sort, setSort] = useState<SortKey>("created_at");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set());
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleted, setDeleted] = useState<DeleteResult | null>(null);
  const queryClient = useQueryClient();

  const { data, isLoading, error } = useQuery({
    queryKey: ["documents", { status, query, docType, sort, order }],
    queryFn: () =>
      api.documents({
        q: query || undefined,
        status: status === "ALL" ? undefined : status,
        document_type: docType || undefined,
        sort,
        order,
      }),
    refetchInterval: (q) => (q.state.data?.items.some((d) => IN_FLIGHT.has(d.status)) ? 1500 : 10_000),
  });

  const setStatus = (value: DocumentStatus | "ALL") => {
    const next = new URLSearchParams(params);
    if (value === "ALL") next.delete("status");
    else next.set("status", value);
    setParams(next, { replace: true });
  };

  const header = (key: SortKey, label: string, align: "right" | "left" = "right") => (
    <th className={cx("px-3 py-2.5 font-medium", align === "left" ? "text-left" : "text-right")}>
      <button
        type="button"
        className="inline-flex items-center gap-1 hover:text-ink"
        onClick={() => {
          if (sort === key) setOrder(order === "asc" ? "desc" : "asc");
          else {
            setSort(key);
            setOrder(key === "supplier_name" || key === "original_filename" ? "asc" : "desc");
          }
        }}
      >
        {label}
        {sort === key && (order === "asc" ? <ArrowUp className="size-3" aria-hidden /> : <ArrowDown className="size-3" aria-hidden />)}
      </button>
    </th>
  );

  const counts = data?.status_counts ?? {};
  const totalCount = Object.values(counts).reduce((a, b) => a + (b ?? 0), 0);

  // Selection only counts rows that are visible and not being processed.
  const deletable = (data?.items ?? []).filter((d) => !IN_FLIGHT.has(d.status));
  const chosen = deletable.filter((d) => selected.has(d.id));
  const allChosen = deletable.length > 0 && chosen.length === deletable.length;
  const toggle = (id: number) => {
    setDeleted(null);
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };
  const toggleAll = () => {
    setDeleted(null);
    setSelected(allChosen ? new Set() : new Set(deletable.map((d) => d.id)));
  };
  const onDeleted = (result: DeleteResult) => {
    setConfirmDelete(false);
    setSelected(new Set());
    setDeleted(result);
    void queryClient.invalidateQueries();
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="מסמכים"
        description="כל המסמכים שהתקבלו מדוא״ל ספקים, כולל מסמכים שנכשלו או ממתינים לבדיקה. נתונים של מסמכים שנקלטו נקראים ישירות מקובץ האקסל."
      />
      <div className="flex flex-wrap items-end gap-3">
        <label className="relative flex-1 basis-72">
          <span className="sr-only">חיפוש</span>
          <Search className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-faint" aria-hidden />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="חיפוש לפי ספק, מספר מסמך, קובץ או אתר…"
            className="h-9 w-full rounded-md border border-line-strong bg-surface ps-9 pe-3 text-sm placeholder:text-faint"
          />
        </label>
        <Select label="סוג מסמך" value={docType} onChange={(event) => setDocType(event.target.value)} className="w-44">
          <option value="">הכול</option>
          <option value="invoice">חשבונית</option>
          <option value="delivery_note">תעודת משלוח</option>
        </Select>
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="סינון לפי סטטוס">
        {STATUS_FILTERS.map((value) => {
          const count = value === "ALL" ? totalCount : counts[value] ?? 0;
          return (
            <button
              key={value}
              type="button"
              onClick={() => setStatus(value)}
              aria-pressed={status === value}
              className={cx(
                "rounded-full px-3 py-1 text-sm ring-1 ring-inset transition-colors",
                status === value ? "bg-brand text-white ring-brand" : "bg-surface text-muted ring-line-strong hover:text-ink",
                value === "NEEDS_REVIEW" && count > 0 && status !== value && "ring-amber-300 text-amber-900",
              )}
            >
              {value === "ALL" ? "הכול" : STATUS_LABELS[value]} <span className="tabular opacity-75">({count})</span>
            </button>
          );
        })}
      </div>

      {deleted && (
        <Notice tone="success" title={deleted.deleted.length === 1 ? "מסמך אחד נמחק" : `נמחקו ${deleted.deleted.length} מסמכים`}>
          {deletionSummary(deleted)}
        </Notice>
      )}

      <Card padded={false}>
        {chosen.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-brand-soft/60 px-4 py-2.5 text-sm">
            <p className="text-ink">
              <span className="font-semibold tabular">{chosen.length}</span> נבחרו
              {chosen.some((d) => d.in_excel) && <span className="text-muted"> · {chosen.filter((d) => d.in_excel).length} מהם רשומים באקסל</span>}
            </p>
            <div className="flex items-center gap-2">
              <Button variant="ghost" onClick={() => setSelected(new Set())}>ביטול הבחירה</Button>
              <Button variant="danger" icon={Trash2} onClick={() => setConfirmDelete(true)}>מחיקה</Button>
            </div>
          </div>
        )}
        {isLoading && <Spinner />}
        {error && <div className="p-4"><ErrorBanner error={error} /></div>}
        {data && data.items.length === 0 && (
          <EmptyState icon={FileText} title={totalCount === 0 ? "עדיין לא התקבלו מסמכים" : "אין מסמכים שתואמים לסינון"}>
            {totalCount === 0 && (
              <>שלחו הודעת דוגמה מתוך <Link className="font-medium text-series-1 underline" to="/emails">סימולטור הדוא"ל</Link> כדי להתחיל.</>
            )}
          </EmptyState>
        )}
        {data && data.items.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-line bg-canvas text-xs text-muted">
                <tr>
                  <th className="w-10 py-2.5 ps-4 pe-1">
                    <input
                      type="checkbox"
                      aria-label="בחירת כל המסמכים המוצגים"
                      checked={allChosen}
                      ref={(el) => {
                        if (el) el.indeterminate = chosen.length > 0 && !allChosen;
                      }}
                      onChange={toggleAll}
                      disabled={deletable.length === 0}
                      className="size-4 cursor-pointer accent-brand align-middle disabled:cursor-not-allowed"
                    />
                  </th>
                  {header("created_at", "מסמך")}
                  {header("supplier_name", "ספק")}
                  <th className="px-3 py-2.5 text-right font-medium">מספר</th>
                  {header("document_date", "תאריך")}
                  <th className="px-3 py-2.5 text-right font-medium">אתר</th>
                  {header("total_amount", "סכום", "left")}
                  {header("status", "סטטוס")}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((doc: DocumentSummary) => {
                  const reason = explainError(doc.error_code) ?? doc.error_message;
                  const busy = IN_FLIGHT.has(doc.status);
                  const isChosen = selected.has(doc.id) && !busy;
                  return (
                    <tr
                      key={doc.id}
                      onClick={() => navigate(`/documents/${doc.id}`)}
                      className={cx("cursor-pointer align-top", isChosen ? "bg-brand-soft/40 hover:bg-brand-soft/60" : "hover:bg-canvas/70")}
                    >
                      <td className="py-2.5 ps-4 pe-1" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          aria-label={`בחירת ${doc.public_id ?? doc.original_filename}`}
                          title={busy ? "המסמך בעיבוד — אפשר למחוק אותו כשהעיבוד יסתיים" : undefined}
                          checked={isChosen}
                          disabled={busy}
                          onChange={() => toggle(doc.id)}
                          className="mt-0.5 size-4 cursor-pointer accent-brand disabled:cursor-not-allowed"
                        />
                      </td>
                      <td className="px-3 py-2.5">
                        <Link to={`/documents/${doc.id}`} className="font-medium text-series-1 hover:underline" onClick={(e) => e.stopPropagation()}>
                          <span className="ltr">{doc.public_id}</span>
                        </Link>
                        <p className="max-w-[220px] truncate text-xs text-muted" title={doc.original_filename}>{doc.original_filename}</p>
                        <p className="text-xs text-faint">{formatDateTime(doc.created_at)}</p>
                      </td>
                      <td className="px-3 py-2.5">
                        <p className="whitespace-nowrap text-ink">{doc.supplier_name ?? <span className="text-faint">—</span>}</p>
                        <p className="text-xs text-muted">{doc.document_type ? DOC_TYPE_LABELS[doc.document_type] : ""}</p>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-muted"><span className="ltr">{doc.document_number ?? "—"}</span></td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-muted tabular">{formatDate(doc.document_date)}</td>
                      <td className="max-w-[200px] px-3 py-2.5 text-muted">{doc.target_site ?? "—"}</td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-left font-medium tabular">{doc.total_amount ? formatMoney(doc.total_amount, doc.currency) : "—"}</td>
                      <td className="px-3 py-2.5">
                        <StatusBadge status={doc.status} />
                        {reason && doc.status !== "COMPLETED" && (
                          <p className="mt-1 max-w-[300px] text-xs text-muted">{reason}</p>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {confirmDelete && chosen.length > 0 && (
        <DeleteDocumentsDialog documents={chosen} onClose={() => setConfirmDelete(false)} onDeleted={onDeleted} />
      )}
    </div>
  );
}
