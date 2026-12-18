const moneyFormatters = new Map<string, Intl.NumberFormat>();

export function formatMoney(value: number | string | null | undefined, currency: string | null = "ILS"): string {
  if (value === null || value === undefined || value === "") return "—";
  const number = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(number)) return String(value);
  const code = currency || "ILS";
  let formatter = moneyFormatters.get(code);
  if (!formatter) {
    try {
      formatter = new Intl.NumberFormat("he-IL", { style: "currency", currency: code, maximumFractionDigits: 2 });
    } catch {
      formatter = new Intl.NumberFormat("he-IL", { maximumFractionDigits: 2 });
    }
    moneyFormatters.set(code, formatter);
  }
  return formatter.format(number);
}

export function formatCompactMoney(value: number): string {
  if (Math.abs(value) >= 1000) {
    return `₪${new Intl.NumberFormat("he-IL", { maximumFractionDigits: 1 }).format(value / 1000)}K`;
  }
  return `₪${Math.round(value)}`;
}

export function formatNumber(value: number | string | null | undefined, digits = 3): string {
  if (value === null || value === undefined || value === "") return "—";
  const number = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(number)) return String(value);
  return new Intl.NumberFormat("he-IL", { maximumFractionDigits: digits }).format(number);
}

export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatDelta(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const points = value * 100;
  const sign = points > 0 ? "+" : points < 0 ? "−" : "±";
  return `${sign}${Math.abs(points).toFixed(1)} נק'`;
}

/** ISO date (YYYY-MM-DD) or datetime → dd/mm/yyyy (Israeli format). */
export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return value;
  return `${match[3]}/${match[2]}/${match[1]}`;
}

/** Backend datetimes are naive UTC; display them in the viewer's local time. */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(/[zZ]|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("he-IL", { dateStyle: "short", timeStyle: "short" }).format(date);
}

export function formatMonth(value: string): string {
  const [year, month] = value.split("-");
  const names = ["ינו", "פבר", "מרץ", "אפר", "מאי", "יוני", "יולי", "אוג", "ספט", "אוק", "נוב", "דצמ"];
  return `${names[Number(month) - 1] ?? month} ${year?.slice(2) ?? ""}`;
}

const LRM = String.fromCharCode(0x200e); // keeps "149 ms" / "88 KB" in left-to-right order inside Hebrew text

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${LRM}${bytes} B`;
  if (bytes < 1024 * 1024) return `${LRM}${(bytes / 1024).toFixed(0)} KB`;
  return `${LRM}${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${LRM}${ms} ms`;
  return `${LRM}${(ms / 1000).toFixed(1)} s`;
}
