import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronLeft, Gauge, Play, TrendingDown, TrendingUp, Equal, Info } from "lucide-react";
import { Fragment, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Button, Card, cx, EmptyState, ErrorBanner, Notice, PageHeader, Select, Spinner, StatusBadge } from "../components/ui";
import { api } from "../services/api";
import type { Comparison, FieldOutcome, Outcome, RegressionCase, RegressionRun, RunMetrics } from "../types/api";
import { formatDateTime, formatDelta, formatDuration, formatPercent } from "../utils/format";
import { FIELD_LABELS, OUTCOME_LABELS, providerLabel } from "../utils/labels";

const OUTCOME_STYLES: Record<Outcome, string> = {
  correct: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  incorrect: "bg-red-50 text-red-800 ring-red-200",
  missing: "bg-amber-50 text-amber-900 ring-amber-300",
  unexpected: "bg-violet-50 text-violet-800 ring-violet-200",
};

const METRIC_LABELS: Record<string, string> = {
  "overall.accuracy": "דיוק כולל",
  "document_fields.accuracy": "דיוק שדות מסמך",
  "line_fields.accuracy": "דיוק שדות שורה",
  "monetary.accuracy": "דיוק סכומים",
  classification_accuracy: "סיווג מסמך",
  supplier_accuracy: "זיהוי ספק",
  document_number_accuracy: "מספר מסמך",
  date_accuracy: "תאריכים",
  line_f1: "התאמת שורות (F1)",
};

function OutcomeChip({ outcome }: { outcome: Outcome }) {
  return <span className={cx("rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset", OUTCOME_STYLES[outcome])}>{OUTCOME_LABELS[outcome]}</span>;
}

function MetricTile({ label, value, help, sub }: { label: string; value: number | null; help: string; sub?: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3" title={help}>
      <p className="flex items-center gap-1 text-xs font-medium text-muted">{label}<Info className="size-3 text-faint" aria-hidden /></p>
      <p className="mt-1 text-2xl font-semibold tabular text-ink">{formatPercent(value)}</p>
      {sub && <p className="text-xs text-faint">{sub}</p>}
    </div>
  );
}

function MetricsGrid({ metrics }: { metrics: RunMetrics }) {
  const o = metrics.overall;
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
      <MetricTile label="דיוק כולל (שדות)" value={o.accuracy} sub={`${o.correct}/${o.scored} שדות נכונים`} help="שדות נכונים מתוך כל השדות שבהם לפחות הצפוי או שחולץ אינו ריק. שדות ריקים בשני הצדדים אינם נספרים." />
      <MetricTile label="דיוק סכומים" value={metrics.monetary.accuracy} sub={`±0.01 ₪ · ${metrics.monetary.scored} ערכים`} help="סכומי מסמך ושורה (לפני מע״מ, מע״מ, סה״כ, מחיר יחידה, סה״כ שורה, הנחה) בטווח ±0.01." />
      <MetricTile label="סיווג מסמך" value={metrics.classification_accuracy} sub={`${metrics.cases} מסמכים`} help="חשבונית / תעודת משלוח / לא נתמך — מסמכים שסווגו נכון." />
      <MetricTile label="זיהוי ספק" value={metrics.supplier_accuracy} help="לפי ח.פ. כשהוא קיים בנתוני האמת, אחרת לפי שם ספק מנורמל." />
      <MetricTile label="מספר מסמך" value={metrics.document_number_accuracy} help="מספר המסמך אחרי נרמול רווחים ומקפים." />
      <MetricTile label="תאריכים" value={metrics.date_accuracy} help="תאריך מסמך ותאריך אספקה שקיימים בנתוני האמת." />
      <MetricTile label="דיוק שדות שורה" value={metrics.line_fields.accuracy} sub={`${metrics.line_fields.scored} שדות`} help="שדות בשורות שהותאמו (כמות, מחיר, יחידה, מק״ט...)." />
      <MetricTile label="התאמת שורות (F1)" value={metrics.line_f1} sub={`${metrics.matched_lines}/${metrics.expected_lines} שורות`} help="שורות שהותאמו בין הצפוי לבין מה שחולץ: לפי מק״ט, שם זהה, או שם דומה (≥80%)." />
      <MetricTile label="שדות חסרים" value={o.missing_rate} sub={`${o.missing} שדות`} help="ערך קיים בנתוני האמת אך לא חולץ — נספר כשגיאה." />
      <MetricTile label="שדות עודפים" value={o.unexpected_rate} sub={`${o.unexpected} שדות`} help="ערך שחולץ אף שבנתוני האמת השדה ריק — מדווח ולא מתעלמים ממנו." />
    </div>
  );
}

function VerdictBanner({ baseline, run }: { baseline: Comparison | null; run: RegressionRun }) {
  if (run.status !== "COMPLETED") return null;
  if (!baseline && run.prompt_status === "active") {
    return (
      <Notice tone="info" title="הרצה זו היא נקודת ההשוואה של הגרסה הפעילה">
        טיוטות שיורצו על אותו סט יושוו מול תוצאות אלה, וכל ירידה בדיוק תסומן.
      </Notice>
    );
  }
  if (!baseline) {
    return (
      <Notice tone="info" title="אין עדיין נקודת השוואה">
        נקודת ההשוואה היא ההרצה האחרונה של הגרסה הפעילה על אותו סט. הריצו את הגרסה הפעילה על סט זה כדי ליצור אותה.
      </Notice>
    );
  }
  const changed = baseline.metrics.filter((m) => m.delta !== null && Math.abs(m.delta) > 0.0001);
  const config = {
    worse: { tone: "error" as const, icon: TrendingDown, title: `גרסה v${run.prompt_version_number} פחות מדויקת מהגרסה הפעילה (v${baseline.baseline_prompt_version_number})` },
    better: { tone: "success" as const, icon: TrendingUp, title: `גרסה v${run.prompt_version_number} מדויקת יותר מהגרסה הפעילה (v${baseline.baseline_prompt_version_number})` },
    same: { tone: "info" as const, icon: Equal, title: `אין שינוי מהותי לעומת הגרסה הפעילה (v${baseline.baseline_prompt_version_number})` },
  }[baseline.verdict];
  return (
    <Notice tone={config.tone} title={config.title}>
      <p className="text-xs">השוואה להרצה #{baseline.baseline_run_id}. ירידה של יותר מנקודת אחוז אחת מסומנת כנסיגה.</p>
      {changed.length > 0 && (
        <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {changed.map((m) => (
            <li key={m.metric}>
              {METRIC_LABELS[m.metric] ?? m.metric}: <span className={cx("font-semibold tabular", (m.delta ?? 0) < 0 ? "text-red-800" : "text-emerald-800")}>{formatDelta(m.delta)}</span>
            </li>
          ))}
        </ul>
      )}
      {baseline.regressions.filter((r) => r.startsWith("case:")).length > 0 && (
        <p className="mt-1 text-xs">מסמכים שנפגעו: {baseline.regressions.filter((r) => r.startsWith("case:")).map((r) => r.slice(5)).join(", ")}</p>
      )}
    </Notice>
  );
}

function FieldRows({ fields, onlyErrors }: { fields: FieldOutcome[]; onlyErrors: boolean }) {
  const rows = onlyErrors ? fields.filter((f) => f.outcome !== "correct") : fields;
  if (rows.length === 0) return <p className="px-3 py-2 text-sm text-emerald-800">כל השדות תקינים</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-xs text-muted">
          <tr>
            <th className="px-3 py-1.5 text-right font-medium">שדה</th>
            <th className="px-3 py-1.5 text-right font-medium">צפוי (אמת)</th>
            <th className="px-3 py-1.5 text-right font-medium">חולץ</th>
            <th className="px-3 py-1.5 text-right font-medium">תוצאה</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((f) => (
            <tr key={f.field}>
              <td className="px-3 py-1.5 text-muted">{FIELD_LABELS[f.field] ?? f.field}</td>
              <td className="px-3 py-1.5" dir="auto">{f.expected ?? <span className="text-faint">—</span>}</td>
              <td className="px-3 py-1.5" dir="auto">{f.actual ?? <span className="text-faint">—</span>}</td>
              <td className="px-3 py-1.5"><OutcomeChip outcome={f.outcome} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CaseDetail({ item }: { item: RegressionCase }) {
  const [onlyErrors, setOnlyErrors] = useState(true);
  if (!item.comparison) return <p className="p-4 text-sm text-muted">{item.error_message}</p>;
  const problemLines = item.comparison.lines.filter((l) => l.match === "unmatched" || l.match === "unexpected" || l.fields.some((f) => f.outcome !== "correct"));
  return (
    <div className="space-y-4 bg-canvas/50 p-4">
      <label className="flex items-center gap-2 text-sm text-muted">
        <input type="checkbox" checked={onlyErrors} onChange={(e) => setOnlyErrors(e.target.checked)} /> הצגת פערים בלבד
      </label>
      {item.error_message && <Notice tone="info">{item.error_message}</Notice>}
      <div className="rounded-md border border-line bg-surface">
        <p className="border-b border-line px-3 py-2 text-xs font-semibold text-muted">שדות מסמך</p>
        <FieldRows fields={item.comparison.document_fields} onlyErrors={onlyErrors} />
      </div>
      <div className="rounded-md border border-line bg-surface">
        <p className="border-b border-line px-3 py-2 text-xs font-semibold text-muted">
          שורות מוצרים · {item.metrics?.matched_lines}/{item.metrics?.expected_lines} הותאמו
        </p>
        {(onlyErrors ? problemLines : item.comparison.lines).map((line, index) => (
          <div key={index} className="border-b border-line last:border-0">
            <p className="flex items-center gap-2 px-3 py-1.5 text-sm">
              <span className="font-medium">{line.product}</span>
              <span className="text-xs text-faint">
                {line.match === "unmatched" ? "שורה צפויה שלא חולצה" : line.match === "unexpected" ? "שורה עודפת שלא קיימת במסמך" : line.match === "fuzzy_name" ? "הותאם לפי שם דומה" : line.match === "product_code" ? 'הותאם לפי מק"ט' : "הותאם לפי שם"}
              </span>
            </p>
            {line.fields.length > 0 && <FieldRows fields={line.fields} onlyErrors={onlyErrors} />}
          </div>
        ))}
        {onlyErrors && problemLines.length === 0 && <p className="px-3 py-2 text-sm text-emerald-800">כל השורות תקינות</p>}
      </div>
    </div>
  );
}

function RunDetail({ runId, runs }: { runId: number; runs: RegressionRun[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const [compareWith, setCompareWith] = useState<number | null>(null);
  const { data: run, error } = useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.run(runId),
    refetchInterval: (q) => (q.state.data?.status === "RUNNING" ? 1000 : false),
  });
  const comparison = useQuery({
    queryKey: ["compare", compareWith, runId],
    queryFn: () => api.compareRuns(compareWith!, runId),
    enabled: compareWith !== null,
  });
  if (error) return <ErrorBanner error={error} />;
  if (!run) return <Spinner />;
  const caseDelta = new Map((comparison.data ?? run.baseline)?.cases.map((c) => [c.case_id, c.delta]) ?? []);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">הרצה #{run.id} · פרומפט v{run.prompt_version_number} · סט {run.dataset_key}</h2>
          <p className="text-sm text-muted">
            {run.mode === "demo" ? "תשובות מדומות (DEMO)" : `${providerLabel(run.provider)} · ${run.model}`} · {formatDateTime(run.started_at)}
          </p>
        </div>
        <Select label="השוואה להרצה אחרת" value={compareWith ?? ""} onChange={(e) => setCompareWith(e.target.value ? Number(e.target.value) : null)} className="w-64">
          <option value="">נקודת ההשוואה האוטומטית</option>
          {runs.filter((r) => r.id !== run.id && r.status === "COMPLETED").map((r) => (
            <option key={r.id} value={r.id}>#{r.id} · v{r.prompt_version_number} · {r.dataset_key} · {formatPercent(r.metrics?.overall.accuracy)}</option>
          ))}
        </Select>
      </div>
      {run.status === "RUNNING" && (
        <div className="space-y-2">
          <p className="text-sm text-muted">מריץ {run.completed_cases}/{run.total_cases} מסמכים…</p>
          <div className="h-2 overflow-hidden rounded-full bg-canvas"><div className="h-full bg-series-1 transition-all" style={{ width: `${(run.completed_cases / Math.max(run.total_cases, 1)) * 100}%` }} /></div>
        </div>
      )}
      {run.status === "FAILED" && <Notice tone="error" title="ההרצה נכשלה">{run.error_message}</Notice>}
      {compareWith && comparison.data ? (
        <VerdictBanner baseline={{ ...comparison.data, baseline_prompt_version_number: runs.find((r) => r.id === compareWith)?.prompt_version_number ?? undefined }} run={run} />
      ) : (
        <VerdictBanner baseline={run.baseline} run={run} />
      )}
      {run.metrics && <MetricsGrid metrics={run.metrics} />}

      {run.cases.length > 0 && (
        <Card title="תוצאות לפי מסמך" padded={false}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-canvas text-xs text-muted">
                <tr>
                  <th className="w-8" />
                  <th className="px-3 py-2 text-right font-medium">מסמך</th>
                  <th className="px-3 py-2 text-right font-medium">סטטוס בתהליך</th>
                  <th className="px-3 py-2 text-left font-medium">דיוק</th>
                  <th className="px-3 py-2 text-left font-medium">שינוי</th>
                  <th className="px-3 py-2 text-left font-medium">שורות</th>
                  <th className="px-3 py-2 text-left font-medium">שגויים</th>
                  <th className="px-3 py-2 text-left font-medium">חסרים</th>
                  <th className="px-3 py-2 text-left font-medium">עודפים</th>
                  <th className="px-3 py-2 text-left font-medium">זמן</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {run.cases.map((item) => {
                  const m = item.metrics;
                  const delta = caseDelta.get(item.case_id);
                  const expanded = open === item.case_id;
                  return (
                    <Fragment key={item.case_id}>
                      <tr className="cursor-pointer hover:bg-canvas/60" onClick={() => setOpen(expanded ? null : item.case_id)}>
                        <td className="px-2 text-faint">{expanded ? <ChevronDown className="size-4" /> : <ChevronLeft className="size-4" />}</td>
                        <td className="px-3 py-2">
                          <p className="font-medium text-ink">{item.filename}</p>
                          <p className="text-xs text-faint ltr">{item.case_id}</p>
                        </td>
                        <td className="px-3 py-2"><StatusBadge status={item.pipeline_status} /></td>
                        <td className={cx("px-3 py-2 text-left font-semibold tabular", (m?.overall.accuracy ?? 0) < 0.95 && "text-amber-800")}>{formatPercent(m?.overall.accuracy)}</td>
                        <td className={cx("px-3 py-2 text-left text-xs tabular", delta && delta < 0 ? "text-red-700" : delta && delta > 0 ? "text-emerald-700" : "text-faint")}>{delta ? formatDelta(delta) : "—"}</td>
                        <td className="px-3 py-2 text-left tabular">{m ? `${m.matched_lines}/${m.expected_lines}` : "—"}</td>
                        <td className="px-3 py-2 text-left tabular">{m?.overall.incorrect ?? "—"}</td>
                        <td className="px-3 py-2 text-left tabular">{m?.overall.missing ?? "—"}</td>
                        <td className="px-3 py-2 text-left tabular">{m?.overall.unexpected ?? "—"}</td>
                        <td className="px-3 py-2 text-left text-xs text-faint tabular">{formatDuration(item.duration_ms)}</td>
                      </tr>
                      {expanded && (
                        <tr>
                          <td colSpan={10} className="p-0"><CaseDetail item={item} /></td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}

export function RegressionPage() {
  const queryClient = useQueryClient();
  const [params] = useSearchParams();
  const prompts = useQuery({ queryKey: ["prompts"], queryFn: api.prompts });
  const prompt = prompts.data?.[0];
  const versions = useQuery({ queryKey: ["prompt-versions", prompt?.id], queryFn: () => api.promptVersions(prompt!.id), enabled: Boolean(prompt) });
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: api.datasets });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const runs = useQuery({
    queryKey: ["runs"],
    queryFn: api.runs,
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "RUNNING") ? 1500 : false),
  });
  const [versionId, setVersionId] = useState<number | null>(params.get("version") ? Number(params.get("version")) : null);
  const [datasetKey, setDatasetKey] = useState("all");
  const [selectedRun, setSelectedRun] = useState<number | null>(null);

  const activeVersion = versions.data?.find((v) => v.status === "active");
  const chosenVersion = versionId ?? activeVersion?.id ?? null;
  const start = useMutation({
    mutationFn: () => api.startRun(chosenVersion!, datasetKey),
    onSuccess: (run) => {
      setSelectedRun(run.id);
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  const currentRun = selectedRun ?? runs.data?.[0]?.id ?? null;
  const dataset = datasets.data?.find((d) => d.key === datasetKey);

  return (
    <div className="space-y-5">
      <PageHeader
        title="בדיקות רגרסיה"
        description="מריצים גרסת פרומפט על סט מסמכי ייחוס עם נתוני אמת שהוגדרו ידנית, ומודדים דיוק שדה-אחר-שדה. כך רואים לפני הפעלה אם שינוי בפרומפט שיפר או פגע. הרצות אינן כותבות לאקסל."
      />
      {health.data?.mode === "demo" && (
        <Notice tone="warning" title="מצב הדגמה: התוצאות מדגימות את מנוע ההערכה, לא את איכות המודל">
          התשובות המדומות כוללות טעויות מתועדות במכוון (למשל כמות שנקראה שגוי מצילום) כדי שהמדדים יהיו משמעותיים. הן אינן תלויות בגרסת
          הפרומפט, ולכן השוואה בין גרסאות משמעותית רק במצב LIVE. ציון גבוה על 14 מסמכים סינתטיים אינו הוכחה לדיוק בייצור.
        </Notice>
      )}
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <Select label="גרסת פרומפט" value={chosenVersion ?? ""} onChange={(e) => setVersionId(Number(e.target.value))} className="w-56">
            {versions.data?.map((v) => (
              <option key={v.id} value={v.id}>v{v.version_number} · {v.status === "active" ? "פעילה" : v.status === "draft" ? "טיוטה" : "קודמת"}</option>
            ))}
          </Select>
          <Select label="סט מסמכים" value={datasetKey} onChange={(e) => setDatasetKey(e.target.value)} className="w-64">
            {datasets.data?.map((d) => <option key={d.key} value={d.key}>{d.name} · {d.cases.length} מסמכים</option>)}
          </Select>
          <Button variant="primary" icon={Play} onClick={() => start.mutate()} loading={start.isPending} disabled={!chosenVersion}>
            הרצת בדיקה
          </Button>
          {dataset && <p className="basis-full text-xs text-muted">{dataset.description}</p>}
        </div>
        {start.error && <div className="mt-3"><ErrorBanner error={start.error} /></div>}
      </Card>

      <div className="grid grid-cols-1 gap-5 2xl:grid-cols-[380px_minmax(0,1fr)]">
        <Card title="היסטוריית הרצות" padded={false}>
          {runs.data && runs.data.length === 0 && <EmptyState icon={Gauge} title="עדיין לא בוצעו הרצות">בחרו גרסה וסט מסמכים ולחצו "הרצת בדיקה".</EmptyState>}
          <ul className="max-h-[70vh] divide-y divide-line overflow-y-auto">
            {runs.data?.map((run) => (
              <li key={run.id}>
                <button type="button" onClick={() => setSelectedRun(run.id)} className={cx("w-full px-4 py-3 text-right hover:bg-canvas", currentRun === run.id && "bg-brand-soft hover:bg-brand-soft")}>
                  <div className="flex items-center justify-between">
                    <span className="font-medium">#{run.id} · v{run.prompt_version_number} <span className="text-xs font-normal text-muted">· {run.dataset_key}</span></span>
                    <span className={cx("text-sm font-semibold tabular", run.status === "FAILED" && "text-red-700")}>
                      {run.status === "RUNNING" ? `${run.completed_cases}/${run.total_cases}` : run.status === "FAILED" ? "נכשל" : formatPercent(run.metrics?.overall.accuracy)}
                    </span>
                  </div>
                  <p className="text-xs text-faint">{formatDateTime(run.started_at)} · {run.mode === "demo" ? "DEMO" : run.model}</p>
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <div>{currentRun !== null && runs.data ? <RunDetail key={currentRun} runId={currentRun} runs={runs.data} /> : null}</div>
      </div>

      <details className="rounded-lg border border-line bg-surface text-sm">
        <summary className="cursor-pointer px-4 py-3 font-semibold">איך מחושבים המדדים?</summary>
        <ul className="list-disc space-y-1 border-t border-line px-8 py-3 text-muted">
          <li>לכל מסמך ייחוס הוגדרו ידנית ערכי אמת (JSON). הערכים מנורמלים לפני השוואה: יוניקוד, רווחים, גרשיים, פורמט תאריך ומספרים.</li>
          <li>שדה נספר רק אם הצפוי או שחולץ אינו ריק. שדה ריק בשני הצדדים אינו מנפח את הדיוק.</li>
          <li>חסר = קיים באמת ולא חולץ (נספר כשגיאה). עודף = חולץ ערך שלא קיים במסמך (מדווח).</li>
          <li>סכומים נחשבים נכונים בטווח ±0.01; כמויות ±0.001.</li>
          <li>שורות מותאמות באופן דטרמיניסטי: מק"ט זהה, שם זהה, ואז שם דומה (≥80%); כל שורה מותאמת פעם אחת, כך שמוצר שמופיע פעמיים נשאר שתי שורות.</li>
          <li>נסיגה = ירידה של יותר מנקודת אחוז אחת במדד כלשהו או במסמך כלשהו, לעומת ההרצה האחרונה של הגרסה הפעילה על אותו סט.</li>
        </ul>
      </details>
    </div>
  );
}
