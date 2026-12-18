import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, BarChart3, FileDown, FileText, Mail, Truck } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChartCard, DataTable, MonthlyBars, PriceLines, RankedBars, type PriceRow } from "../components/charts";
import { ActiveFilterChips, FilterFields } from "../components/filters";
import { Button, Card, cx, EmptyState, ErrorBanner, PageHeader, Select, Spinner, StatusBadge } from "../components/ui";
import { useLedgerFilters } from "../features/ledgerFilters";
import { api } from "../services/api";
import { formatDate, formatDateTime, formatMoney, formatMonth, formatNumber } from "../utils/format";
import { DOC_TYPE_LABELS } from "../utils/labels";

function Kpi({ label, value, hint, tone, to }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "warning"; to?: string }) {
  const body = (
    <div
      className={cx(
        "h-full rounded-lg border bg-surface px-4 py-3.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]",
        tone === "warning" ? "border-amber-300" : "border-line",
        to && "transition-colors hover:border-line-strong",
      )}
    >
      <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
        {tone === "warning" && <AlertTriangle className="size-3.5 text-amber-600" aria-hidden />}
        {label}
      </p>
      <p className="mt-1.5 whitespace-nowrap text-xl font-semibold text-ink tabular sm:text-2xl">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  );
  return to ? <Link to={to}>{body}</Link> : body;
}

export function DashboardPage() {
  const { filters, setFilters, openExport } = useLedgerFilters();
  const [product, setProduct] = useState<string>("");

  const options = useQuery({ queryKey: ["analytics", "filters"], queryFn: api.filterOptions });
  const summary = useQuery({ queryKey: ["analytics", "summary", filters], queryFn: () => api.summary(filters) });
  const suppliers = useQuery({ queryKey: ["analytics", "suppliers", filters], queryFn: () => api.suppliers(filters) });
  const sites = useQuery({ queryKey: ["analytics", "sites", filters], queryFn: () => api.sites(filters) });
  const monthly = useQuery({ queryKey: ["analytics", "monthly", filters], queryFn: () => api.monthly(filters) });
  const deliveries = useQuery({ queryKey: ["analytics", "deliveries", filters], queryFn: () => api.deliveryNotes(filters) });
  const recent = useQuery({ queryKey: ["analytics", "recent"], queryFn: api.recent, refetchInterval: 10_000 });

  // Price trends: list the available product series, default to the one with the most data points.
  const productList = useQuery({ queryKey: ["analytics", "products", filters], queryFn: () => api.priceTrends(filters) });
  const products = productList.data?.products ?? [];
  const selectedProduct = products.some((p) => p.key === product) ? product : products[0]?.key ?? "";
  const trendQuery = useQuery({
    queryKey: ["analytics", "trend", filters, selectedProduct],
    queryFn: () => api.priceTrends({ ...filters, product: selectedProduct }),
    enabled: Boolean(selectedProduct),
  });
  const trend = trendQuery.data?.trend ?? null;
  const supplierOrder = useMemo(() => (options.data?.suppliers ?? []).map((s) => s.label), [options.data]);

  const priceData = useMemo(() => {
    if (!trend) return { rows: [] as PriceRow[], series: [] as string[] };
    const names = [...new Set(trend.points.map((p) => p.supplier ?? "—"))].sort(
      (a, b) => supplierOrder.indexOf(a) - supplierOrder.indexOf(b),
    );
    const byDate = new Map<string, PriceRow>();
    for (const point of trend.points) {
      if (!point.date) continue;
      const row = byDate.get(point.date) ?? { date: point.date };
      row[point.supplier ?? "—"] = point.unit_price;
      byDate.set(point.date, row);
    }
    return { rows: [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date)), series: names };
  }, [trend, supplierOrder]);

  const loading = summary.isLoading;
  const hasFilters = Object.values(filters).some(Boolean);
  const empty = summary.data && summary.data.documents === 0 && !hasFilters;

  return (
    <div className="space-y-5">
      <PageHeader
        title="לוח בקרה פיננסי"
        description={
          <>
            כל המדדים מחושבים מקובץ האקסל המצטבר. <strong className="font-medium text-ink">הוצאות מחושבות מחשבוניות בלבד</strong> — תעודות
            משלוח מוצגות בנפרד כדי שאותה רכישה לא תיספר פעמיים.
          </>
        }
      />

      <Card padded={false}>
        <div className="p-4">
          <FilterFields value={filters} onChange={setFilters} options={options.data} />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-line bg-canvas/50 px-4 py-2.5">
          <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5 text-sm text-muted">
            {summary.data && (
              <span className="whitespace-nowrap">
                <span className="font-semibold text-ink tabular">{formatNumber(summary.data.documents)}</span>{" "}
                {hasFilters ? "מסמכים תואמים לסינון" : "מסמכים בקובץ האקסל"}
              </span>
            )}
            <ActiveFilterChips value={filters} onChange={setFilters} options={options.data} />
          </div>
          <Button icon={FileDown} onClick={openExport} disabled={!summary.data?.documents}>
            {hasFilters ? "ייצוא הסינון לאקסל" : "ייצוא לאקסל"}
          </Button>
        </div>
      </Card>

      {summary.error && <ErrorBanner error={summary.error} />}
      {loading && <Spinner />}
      {empty && (
        <Card>
          <EmptyState icon={BarChart3} title="עדיין אין נתונים בקובץ האקסל">
            הלוח מתמלא ממסמכים שעברו עיבוד ואימות. היכנסו ל<Link className="font-medium text-series-1 underline" to="/emails">סימולטור הדוא"ל</Link> ושלחו הודעת דוגמה — או את כל הדוגמאות בלחיצה אחת.
          </EmptyState>
        </Card>
      )}

      {summary.data && !empty && (
        <>
          {/* Six tiles fit next to the sidebar only from ~1500px; below that, two rows of three. */}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-6">
            <Kpi label='סה"כ הוצאות (כולל מע"מ)' value={formatMoney(summary.data.total_spend)} hint={`${summary.data.invoices} חשבוניות`} />
            <Kpi label='מע"מ' value={formatMoney(summary.data.total_vat)} hint="מתוך סך ההוצאות" />
            <Kpi label="ממוצע לחשבונית" value={formatMoney(summary.data.average_invoice)} />
            <Kpi label="מסמכים שנקלטו" value={formatNumber(summary.data.documents)} hint={`${summary.data.delivery_notes} תעודות משלוח`} to="/documents?status=COMPLETED" />
            <Kpi label="ספקים" value={formatNumber(summary.data.suppliers)} hint={`${summary.data.sites} אתרים`} />
            <Kpi
              label="ממתינים לבדיקה"
              value={formatNumber(summary.data.needs_review)}
              hint={summary.data.needs_review ? "לחצו לטיפול" : "אין מסמכים פתוחים"}
              tone={summary.data.needs_review ? "warning" : undefined}
              to="/documents?status=NEEDS_REVIEW"
            />
          </div>
          {Object.keys(summary.data.spend_by_currency).some((c) => c !== "ILS") && (
            <p className="text-xs text-muted">
              סכומים במטבעות אחרים אינם נכללים בסכום בשקלים:{" "}
              {Object.entries(summary.data.spend_by_currency).filter(([c]) => c !== "ILS").map(([c, v]) => `${c} ${formatNumber(v, 2)}`).join(", ")}
            </p>
          )}

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <ChartCard
              title="הוצאות לפי ספק"
              subtitle="חשבוניות בלבד, בשקלים"
              table={
                <DataTable
                  columns={[{ key: "s", label: "ספק" }, { key: "t", label: 'סה"כ', numeric: true }, { key: "i", label: "חשבוניות", numeric: true }, { key: "d", label: "ת. משלוח", numeric: true }]}
                  rows={(suppliers.data ?? []).map((r) => ({ s: r.supplier, t: formatMoney(r.total), i: r.invoices, d: r.delivery_notes }))}
                />
              }
            >
              <RankedBars
                valueLabel="הוצאה"
                rows={(suppliers.data ?? []).filter((r) => r.total > 0).map((r) => ({ label: r.supplier, value: r.total, detail: `${r.invoices} חשבוניות · ${r.delivery_notes} ת. משלוח` }))}
              />
            </ChartCard>
            <ChartCard
              title="הוצאות לפי אתר"
              subtitle="חשבוניות בלבד, בשקלים"
              table={
                <DataTable
                  columns={[{ key: "s", label: "אתר" }, { key: "t", label: 'סה"כ', numeric: true }, { key: "i", label: "חשבוניות", numeric: true }, { key: "d", label: "ת. משלוח", numeric: true }]}
                  rows={(sites.data ?? []).map((r) => ({ s: r.site, t: formatMoney(r.total), i: r.invoices, d: r.delivery_notes }))}
                />
              }
            >
              <RankedBars
                valueLabel="הוצאה"
                rows={(sites.data ?? []).filter((r) => r.total > 0).map((r) => ({ label: r.site, value: r.total, detail: `${r.invoices} חשבוניות · ${r.delivery_notes} ת. משלוח` }))}
              />
            </ChartCard>
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <ChartCard
              title="מגמת הוצאות חודשית"
              subtitle="לפי תאריך החשבונית"
              table={
                <DataTable
                  columns={[{ key: "m", label: "חודש" }, { key: "s", label: "הוצאה", numeric: true }, { key: "i", label: "חשבוניות", numeric: true }, { key: "d", label: "ת. משלוח", numeric: true }]}
                  rows={(monthly.data ?? []).map((r) => ({ m: formatMonth(r.month), s: formatMoney(r.spend), i: r.invoices, d: r.delivery_notes }))}
                />
              }
            >
              <MonthlyBars data={(monthly.data ?? []).map((r) => ({ month: r.month, label: formatMonth(r.month), spend: r.spend, invoices: r.invoices, deliveryNotes: r.delivery_notes }))} />
            </ChartCard>

            <ChartCard
              title="מחירי חומרי גלם לאורך זמן"
              subtitle={trend ? `${trend.product_name} · מחיר ליחידת ${trend.unit ?? "—"} לפני מע"מ, מחשבוניות` : "מחיר יחידה מחשבוניות"}
              table={
                <DataTable
                  columns={[{ key: "d", label: "תאריך" }, { key: "s", label: "ספק" }, { key: "p", label: "מחיר", numeric: true }, { key: "q", label: "כמות", numeric: true }, { key: "n", label: "מסמך" }]}
                  rows={(trend?.points ?? []).map((p) => ({ d: formatDate(p.date), s: p.supplier, p: formatMoney(p.unit_price), q: formatNumber(p.quantity), n: p.document_id }))}
                />
              }
            >
              <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
                <Select label="מוצר" value={selectedProduct} onChange={(e) => setProduct(e.target.value)} className="w-64">
                  {products.map((p) => (
                    <option key={p.key} value={p.key}>{p.product_name} · {p.unit ?? "—"} ({p.points})</option>
                  ))}
                </Select>
                {trend?.change_ratio !== null && trend?.change_ratio !== undefined && (
                  <p className="text-sm text-muted">
                    שינוי מהמחיר הראשון לאחרון:{" "}
                    <span className={cx("font-semibold tabular", trend.change_ratio > 0 ? "text-red-700" : "text-emerald-700")}>
                      {trend.change_ratio > 0 ? "▲" : trend.change_ratio < 0 ? "▼" : ""} {(Math.abs(trend.change_ratio) * 100).toFixed(1)}%
                    </span>
                  </p>
                )}
              </div>
              {priceData.rows.length > 0 ? (
                <PriceLines data={priceData.rows} series={priceData.series} unit={trend?.unit ?? ""} />
              ) : (
                <EmptyState icon={BarChart3} title="אין נתוני מחיר למוצר זה" />
              )}
              <p className="mt-2 text-xs text-faint">מוצרים ביחידות מידה או מטבעות שונים מוצגים כסדרות נפרדות ואינם מעורבבים.</p>
            </ChartCard>
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <Card title={<span className="flex items-center gap-2"><Truck className="size-4" aria-hidden /> תעודות משלוח (מוצג בנפרד מהוצאות)</span>}>
              {deliveries.data && deliveries.data.count > 0 ? (
                <div className="space-y-4 text-sm">
                  <p className="text-muted"><span className="text-2xl font-semibold text-ink">{deliveries.data.count}</span> תעודות משלוח בתקופה</p>
                  <div>
                    <p className="mb-1 text-xs font-semibold text-faint">לפי אתר</p>
                    <ul className="space-y-1">{deliveries.data.by_site.map((s) => <li key={s.site} className="flex justify-between"><span>{s.site}</span><span className="tabular text-muted">{s.count}</span></li>)}</ul>
                  </div>
                  <div>
                    <p className="mb-1 text-xs font-semibold text-faint">כמויות שסופקו (מובילים)</p>
                    <ul className="space-y-1">
                      {deliveries.data.top_products.slice(0, 6).map((p) => (
                        <li key={`${p.product_name}-${p.unit}`} className="flex justify-between gap-3"><span>{p.product_name}</span><span className="tabular text-muted">{formatNumber(p.quantity)} {p.unit === "kg" ? 'ק"ג' : p.unit === "unit" ? "יח'" : p.unit ?? ""}</span></li>
                      ))}
                    </ul>
                  </div>
                </div>
              ) : (
                <EmptyState icon={Truck} title="אין תעודות משלוח בתקופה" />
              )}
            </Card>
            <Card title="פעילות אחרונה" padded={false}>
              {recent.data && recent.data.length > 0 ? (
                <ul className="divide-y divide-line">
                  {recent.data.map((doc) => (
                    <li key={doc.id}>
                      <Link to={`/documents/${doc.id}`} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm hover:bg-canvas/70">
                        <div className="min-w-0">
                          <p className="truncate font-medium text-ink">
                            {doc.supplier_name ?? doc.original_filename}
                            {doc.document_type && <span className="font-normal text-muted"> · {DOC_TYPE_LABELS[doc.document_type]} {doc.document_number && <span className="ltr">{doc.document_number}</span>}</span>}
                          </p>
                          <p className="text-xs text-faint">{formatDateTime(doc.updated_at ?? doc.created_at)}{doc.total_amount ? ` · ${formatMoney(doc.total_amount, doc.currency)}` : ""}</p>
                        </div>
                        <StatusBadge status={doc.status} />
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon={Mail} title="אין פעילות עדיין" />
              )}
            </Card>
          </div>
          <p className="flex items-center gap-1.5 text-xs text-faint">
            <FileText className="size-3.5" aria-hidden />
            הסכומים והגרפים מחושבים מקובץ האקסל <span className="ltr">financial_documents.xlsx</span> — חשבוניות בלבד; תעודות משלוח אינן נספרות בהוצאות.
          </p>
        </>
      )}
    </div>
  );
}
