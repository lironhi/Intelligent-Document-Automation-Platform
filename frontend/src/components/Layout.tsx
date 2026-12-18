import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  FileDown,
  FileSpreadsheet,
  FileText,
  FlaskConical,
  Gauge,
  Mail,
  ScrollText,
  type LucideIcon,
} from "lucide-react";
import { useMemo, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { ExcelExportDialog } from "../features/ExcelExportDialog";
import { LedgerFiltersContext, type LedgerFiltersState } from "../features/ledgerFilters";
import { api, type AnalyticsQuery } from "../services/api";
import { providerLabel } from "../utils/labels";
import { cx } from "./ui";

const NAV: { to: string; label: string; icon: LucideIcon; hint: string }[] = [
  { to: "/", label: "לוח בקרה", icon: BarChart3, hint: "הוצאות, ספקים ומחירים" },
  { to: "/documents", label: "מסמכים", icon: FileText, hint: "כל המסמכים שהתקבלו" },
  { to: "/emails", label: "סימולטור דוא\"ל", icon: Mail, hint: "קליטת הודעות מספקים" },
  { to: "/prompts", label: "ניהול פרומפטים", icon: ScrollText, hint: "הנחיות למודל וגרסאות" },
  { to: "/playground", label: "מעבדת מסמכים", icon: FlaskConical, hint: "בדיקה ללא שמירה" },
  { to: "/regression", label: "בדיקות רגרסיה", icon: Gauge, hint: "מדידת דיוק מול אמת" },
];

function ModeBanner() {
  const { data: health } = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000 });
  if (!health) return null;
  if (health.mode === "demo") {
    return (
      <div className="border-b border-amber-300 bg-amber-50 px-6 py-2 text-sm text-amber-950">
        <strong className="font-semibold">מצב הדגמה (DEMO MODE)</strong>
        <span className="mx-2 text-amber-800">·</span>
        תשובות ה-AI מדומות מקבצי דוגמה ידועים בלבד, ואינן תוצאה של מודל חי. כל שאר התהליך — קליטת דוא"ל, אימות, כפילויות ואקסל — אמיתי.
      </div>
    );
  }
  if (!health.live_ready) {
    return (
      <div className="border-b border-red-300 bg-red-50 px-6 py-2 text-sm text-red-900">
        <strong className="font-semibold">מצב LIVE לא מוגדר</strong>
        <span className="mx-2">·</span>
        {health.ai.configuration_error ?? "חסר מפתח API"} — מסמכים ייכשלו עד להגדרה. אין מעבר שקט לתשובות מדומות.
      </div>
    );
  }
  const simulated = health.workbook.simulated_documents ?? 0;
  if (simulated > 0) {
    // LIVE on a workbook that still holds DEMO rows: the dashboard would silently mix both.
    return (
      <div className="border-b border-amber-300 bg-amber-50 px-6 py-2 text-sm text-amber-950">
        <strong className="font-semibold">האקסל מכיל {simulated} מסמכים ממצב הדגמה</strong>
        <span className="mx-2 text-amber-800">·</span>
        הם עובדו עם תשובות AI מדומות (עמודת "מודל": simulated) ונכללים בלוח הבקרה. לנתוני LIVE בלבד יש להתחיל מנפח נתונים נקי.
      </div>
    );
  }
  return null;
}

function HealthBadge() {
  const { data: health, isError } = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000 });
  if (isError) return <span className="rounded-full bg-red-50 px-2.5 py-1 text-xs font-medium text-red-800 ring-1 ring-red-200">השרת לא זמין</span>;
  if (!health) return null;
  const live = health.mode === "live";
  // LIVE without a working configuration must not look healthy (green).
  const tone = !live ? "demo" : health.live_ready ? "live" : "broken";
  const styles = {
    demo: ["bg-amber-50 text-amber-900 ring-amber-300", "bg-amber-500"],
    live: ["bg-emerald-50 text-emerald-800 ring-emerald-200", "bg-emerald-600"],
    broken: ["bg-red-50 text-red-800 ring-red-200", "bg-red-600"],
  }[tone];
  return (
    <span
      className={cx("inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ring-1", styles[0])}
      title={live ? `ספק AI: ${providerLabel(health.ai.provider)} · מודל: ${health.ai.model}` : "תשובות AI מדומות"}
    >
      <span className={cx("size-2 rounded-full", styles[1])} aria-hidden />
      {!live ? "DEMO · AI מדומה" : (
        <>
          LIVE{tone === "broken" && " · לא מוגדר"} · <span className="ltr">{health.ai.model}</span>
        </>
      )}
    </span>
  );
}

export function Layout() {
  const { data: health } = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000 });
  const [filters, setFilters] = useState<AnalyticsQuery>({});
  const [exportOpen, setExportOpen] = useState(false);
  const ledgerFilters = useMemo<LedgerFiltersState>(() => ({ filters, setFilters, openExport: () => setExportOpen(true) }), [filters]);
  return (
    <LedgerFiltersContext.Provider value={ledgerFilters}>
      <div className="flex min-h-screen">
        <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col bg-brand text-white lg:flex">
          <div className="flex items-center gap-2.5 px-5 pb-6 pt-5">
            <div className="grid size-9 place-items-center rounded-md bg-white/10">
              <FileSpreadsheet className="size-5" aria-hidden />
            </div>
            <div className="leading-tight">
              <p className="font-semibold">ירזין סלע</p>
              <p className="text-xs text-white/60">אוטומציית מסמכי ספקים</p>
            </div>
          </div>
          <nav className="flex-1 space-y-0.5 px-3" aria-label="ניווט ראשי">
            {NAV.map(({ to, label, icon: Icon, hint }) => (
              <NavLink
                key={to}
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  cx(
                    "flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors",
                    isActive ? "bg-white/12 font-medium text-white" : "text-white/70 hover:bg-white/6 hover:text-white",
                  )
                }
                title={hint}
              >
                <Icon className="size-4 shrink-0" aria-hidden />
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="border-t border-white/10 px-5 py-4 text-xs text-white/55">
            {health?.workbook.exists ? (
              <p>
                קובץ אקסל: <span className="ltr">{health.workbook.filename}</span>
                <br />
                {health.workbook.documents ?? 0} מסמכים · {health.workbook.lines ?? 0} שורות
              </p>
            ) : (
              <p>קובץ האקסל ייווצר עם המסמך הראשון</p>
            )}
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center justify-between gap-3 border-b border-line bg-surface px-4 py-3 sm:px-6">
            <nav className="flex gap-1 overflow-x-auto lg:hidden" aria-label="ניווט">
              {NAV.map(({ to, label }) => (
                <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => cx("whitespace-nowrap rounded px-2 py-1 text-sm", isActive ? "bg-brand-soft text-brand" : "text-muted")}>
                  {label}
                </NavLink>
              ))}
            </nav>
            <div className="hidden text-sm text-muted lg:block">דוא"ל ספקים ← חילוץ AI ← אימות ← אקסל ← ניתוח</div>
            <div className="flex items-center gap-3">
              <HealthBadge />
              <button
                type="button"
                onClick={() => setExportOpen(true)}
                aria-haspopup="dialog"
                aria-label="ייצוא לאקסל"
                className="inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-md bg-brand px-2.5 py-2 text-sm font-medium text-white hover:bg-brand-strong sm:px-3.5"
              >
                <FileDown className="size-4" aria-hidden />
                <span className="hidden sm:inline">ייצוא לאקסל</span>
              </button>
            </div>
          </header>
          <ModeBanner />
          <main className="mx-auto w-full max-w-[1480px] flex-1 px-4 py-6 sm:px-6">
            <Outlet />
          </main>
        </div>
        {exportOpen && <ExcelExportDialog initial={filters} onClose={() => setExportOpen(false)} />}
      </div>
    </LedgerFiltersContext.Provider>
  );
}
