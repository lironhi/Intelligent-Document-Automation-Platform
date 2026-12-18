import { X, type LucideIcon } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { cx } from "./ui";

const ICON_TONES = {
  brand: "bg-brand-soft text-brand",
  danger: "bg-red-50 text-red-700",
};

/**
 * Modal dialog on the native <dialog> element (focus trap and top layer from the browser). Escape, the
 * close button and a click on the backdrop call `onClose`; the parent unmounts it. With
 * `dismissable={false}` (e.g. while a request runs) those are ignored.
 */
export function Modal({
  title,
  description,
  icon: Icon,
  tone = "brand",
  size = "lg",
  dismissable = true,
  onClose,
  footer,
  children,
}: {
  title: ReactNode;
  description?: ReactNode;
  icon: LucideIcon;
  tone?: keyof typeof ICON_TONES;
  size?: "md" | "lg";
  dismissable?: boolean;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  const close = () => dismissable && onClose();

  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => e.target === e.currentTarget && close()}
      aria-labelledby={titleId}
      className={cx(
        "m-auto max-h-[calc(100dvh-2rem)] overflow-hidden rounded-xl border border-line bg-surface p-0 text-ink shadow-[0_24px_48px_-12px_rgba(16,24,40,0.28)] backdrop:bg-brand-strong/45",
        size === "lg" ? "w-[min(42rem,calc(100vw-2rem))]" : "w-[min(34rem,calc(100vw-2rem))]",
      )}
    >
      <div className="flex max-h-[calc(100dvh-2rem)] flex-col">
        <header className="flex items-start gap-3 border-b border-line px-5 py-4">
          <div className={cx("grid size-9 shrink-0 place-items-center rounded-md", ICON_TONES[tone])}>
            <Icon className="size-5" aria-hidden />
          </div>
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="font-semibold text-ink">{title}</h2>
            {description && <p className="text-sm text-muted">{description}</p>}
          </div>
          <button
            type="button"
            onClick={close}
            disabled={!dismissable}
            aria-label="סגירה"
            className="rounded-md p-1.5 text-muted hover:bg-canvas hover:text-ink disabled:opacity-40"
          >
            <X className="size-4" aria-hidden />
          </button>
        </header>
        <div className="space-y-4 overflow-y-auto px-4 py-4 sm:px-5">{children}</div>
        {footer && <footer className="flex items-center justify-end gap-2 border-t border-line bg-canvas/60 px-5 py-3">{footer}</footer>}
      </div>
    </dialog>
  );
}
