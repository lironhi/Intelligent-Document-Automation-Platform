import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Circle,
  Copy,
  Info,
  Loader2,
  type LucideIcon,
  Ban,
  XCircle,
} from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode, SelectHTMLAttributes } from "react";
import { ApiError } from "../services/api";
import type { DocumentStatus, Severity } from "../types/api";
import { explainError, STATUS_HELP, STATUS_LABELS } from "../utils/labels";

export function cx(...classes: (string | false | null | undefined)[]): string {
  return classes.filter(Boolean).join(" ");
}

type Variant = "primary" | "secondary" | "ghost" | "danger";

export function Button({
  variant = "secondary",
  icon: Icon,
  loading,
  className,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; icon?: LucideIcon; loading?: boolean }) {
  const styles: Record<Variant, string> = {
    primary: "bg-brand text-white hover:bg-brand-strong disabled:bg-brand/50",
    secondary: "bg-surface text-ink border border-line-strong hover:bg-canvas disabled:text-faint",
    ghost: "text-muted hover:bg-canvas hover:text-ink disabled:text-faint",
    danger: "bg-red-700 text-white hover:bg-red-800 disabled:bg-red-300",
  };
  return (
    <button
      type="button"
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed",
        styles[variant],
        className,
      )}
      disabled={loading || props.disabled}
      {...props}
    >
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : Icon ? <Icon className="size-4" aria-hidden /> : null}
      {children}
    </button>
  );
}

export function Card({ title, actions, children, className, padded = true }: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  padded?: boolean;
}) {
  return (
    <section className={cx("rounded-lg border border-line bg-surface shadow-[0_1px_2px_rgba(16,24,40,0.04)]", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={padded ? "p-4" : undefined}>{children}</div>
    </section>
  );
}

const STATUS_STYLES: Record<DocumentStatus, { className: string; icon: LucideIcon }> = {
  RECEIVED: { className: "bg-slate-100 text-slate-700 ring-slate-200", icon: Circle },
  PROCESSING: { className: "bg-sky-50 text-sky-800 ring-sky-200", icon: Loader2 },
  EXTRACTED: { className: "bg-sky-50 text-sky-800 ring-sky-200", icon: Loader2 },
  VALIDATED: { className: "bg-sky-50 text-sky-800 ring-sky-200", icon: CheckCircle2 },
  COMPLETED: { className: "bg-emerald-50 text-emerald-800 ring-emerald-200", icon: CheckCircle2 },
  NEEDS_REVIEW: { className: "bg-amber-50 text-amber-900 ring-amber-300", icon: AlertTriangle },
  DUPLICATE: { className: "bg-violet-50 text-violet-800 ring-violet-200", icon: Copy },
  UNSUPPORTED: { className: "bg-slate-100 text-slate-700 ring-slate-300", icon: Ban },
  FAILED: { className: "bg-red-50 text-red-800 ring-red-200", icon: XCircle },
};

export function StatusBadge({ status, size = "sm" }: { status: DocumentStatus; size?: "sm" | "md" }) {
  const style = STATUS_STYLES[status];
  const Icon = style.icon;
  const spinning = status === "PROCESSING" || status === "EXTRACTED";
  return (
    <span
      title={STATUS_HELP[status]}
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-medium ring-1 ring-inset",
        size === "sm" ? "px-2 py-0.5 text-xs" : "px-3 py-1 text-sm",
        style.className,
      )}
    >
      <Icon className={cx(size === "sm" ? "size-3.5" : "size-4", spinning && "animate-spin")} aria-hidden />
      {STATUS_LABELS[status]}
    </span>
  );
}

export function Tag({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "brand" | "amber" }) {
  const tones = {
    neutral: "bg-canvas text-muted ring-line",
    brand: "bg-brand-soft text-brand ring-brand/15",
    amber: "bg-amber-50 text-amber-900 ring-amber-200",
  };
  return <span className={cx("inline-flex rounded px-1.5 py-0.5 text-xs ring-1 ring-inset", tones[tone])}>{children}</span>;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted" role="status">
      <Loader2 className="size-5 animate-spin" aria-hidden />
      {label ?? "טוען…"}
    </div>
  );
}

export function EmptyState({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      <Icon className="size-8 text-faint" aria-hidden />
      <p className="font-medium text-ink">{title}</p>
      {children && <div className="max-w-md text-sm text-muted">{children}</div>}
    </div>
  );
}

export function ErrorBanner({ error, title }: { error: unknown; title?: string }) {
  const apiError = error instanceof ApiError ? error : null;
  const explanation = explainError(apiError?.code);
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div role="alert" className="flex gap-3 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900">
      <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="space-y-1">
        <p className="font-medium">{title ?? explanation ?? "הפעולה נכשלה"}</p>
        {message && message !== explanation && <p className="text-red-800/90">{message}</p>}
      </div>
    </div>
  );
}

const NOTICE_TONES = {
  info: { className: "border-sky-200 bg-sky-50 text-sky-900", icon: Info },
  warning: { className: "border-amber-200 bg-amber-50 text-amber-950", icon: AlertTriangle },
  success: { className: "border-emerald-200 bg-emerald-50 text-emerald-900", icon: CheckCircle2 },
  error: { className: "border-red-200 bg-red-50 text-red-900", icon: AlertCircle },
};

export function Notice({ tone = "info", children, title }: { tone?: keyof typeof NOTICE_TONES; children?: ReactNode; title?: ReactNode }) {
  const config = NOTICE_TONES[tone];
  const Icon = config.icon;
  return (
    <div className={cx("flex gap-3 rounded-md border px-4 py-3 text-sm", config.className)}>
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="space-y-1">
        {title && <p className="font-medium">{title}</p>}
        {children && <div>{children}</div>}
      </div>
    </div>
  );
}

export const SEVERITY_STYLES: Record<Severity, { className: string; icon: LucideIcon; label: string }> = {
  error: { className: "text-red-800 bg-red-50 border-red-200", icon: XCircle, label: "חוסם" },
  warning: { className: "text-amber-950 bg-amber-50 border-amber-200", icon: AlertTriangle, label: "אזהרה" },
  info: { className: "text-sky-900 bg-sky-50 border-sky-200", icon: Info, label: "מידע" },
};

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-ink">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Select({ label, className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement> & { label: string }) {
  return (
    <label className={cx("flex flex-col gap-1 text-xs font-medium text-muted", className)}>
      {label}
      <select
        className="h-9 rounded-md border border-line-strong bg-surface px-2.5 text-sm font-normal text-ink focus:border-series-1"
        {...props}
      >
        {children}
      </select>
    </label>
  );
}

export function TextInput({ label, className, ...props }: React.InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  return (
    <label className={cx("flex flex-col gap-1 text-xs font-medium text-muted", className)}>
      {label}
      <input
        className="h-9 rounded-md border border-line-strong bg-surface px-2.5 text-sm font-normal text-ink placeholder:text-faint focus:border-series-1"
        {...props}
      />
    </label>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: {
  tabs: { key: T; label: ReactNode }[];
  value: T;
  onChange: (key: T) => void;
}) {
  return (
    // Scrolls sideways on narrow screens; the baseline is an inset shadow so the active underline is not clipped.
    <div role="tablist" className="flex gap-1 overflow-x-auto shadow-[inset_0_-1px_0_var(--color-line)]">
      {tabs.map((tab) => (
        <button
          key={tab.key}
          role="tab"
          type="button"
          aria-selected={value === tab.key}
          onClick={() => onChange(tab.key)}
          className={cx(
            "shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-sm transition-colors",
            value === tab.key ? "border-brand font-medium text-ink" : "border-transparent text-muted hover:text-ink",
          )}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
