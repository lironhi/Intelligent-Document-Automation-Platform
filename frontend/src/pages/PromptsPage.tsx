import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { diffLines } from "diff";
import { CheckCircle2, FlaskConical, Gauge, GitCompare, History, Lock, PencilLine, Save, ShieldCheck, Undo2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Card, cx, ErrorBanner, Notice, PageHeader, Select, Spinner, Tag } from "../components/ui";
import { api } from "../services/api";
import type { PromptVersion } from "../types/api";
import { formatDateTime } from "../utils/format";

const VERSION_STATUS: Record<PromptVersion["status"], { label: string; className: string }> = {
  active: { label: "פעיל בייצור", className: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
  draft: { label: "טיוטה", className: "bg-sky-50 text-sky-800 ring-sky-200" },
  archived: { label: "היה פעיל", className: "bg-slate-100 text-slate-600 ring-slate-200" },
};

function VersionStatus({ status }: { status: PromptVersion["status"] }) {
  const style = VERSION_STATUS[status];
  return <span className={cx("inline-flex rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", style.className)}>{style.label}</span>;
}

function DiffView({ base, target }: { base: PromptVersion; target: PromptVersion }) {
  const parts = useMemo(() => diffLines(base.content, target.content), [base, target]);
  const added = parts.filter((p) => p.added).reduce((n, p) => n + (p.count ?? 0), 0);
  const removed = parts.filter((p) => p.removed).reduce((n, p) => n + (p.count ?? 0), 0);
  return (
    <div className="space-y-2">
      <p className="text-sm text-muted">
        השוואה בין גרסה {base.version_number} לגרסה {target.version_number}:{" "}
        <span className="text-emerald-700">+{added} שורות</span> · <span className="text-red-700">−{removed} שורות</span>
      </p>
      <div dir="ltr" className="max-h-[60vh] overflow-auto rounded-md border border-line font-mono text-xs leading-relaxed">
        {parts.map((part, index) =>
          part.value
            .replace(/\n$/, "")
            .split("\n")
            .map((line, lineIndex) => (
              <div
                key={`${index}-${lineIndex}`}
                dir="auto"
                className={cx(
                  "whitespace-pre-wrap px-3 py-0.5",
                  part.added && "bg-emerald-50 text-emerald-900",
                  part.removed && "bg-red-50 text-red-900 line-through decoration-red-300",
                  !part.added && !part.removed && "text-muted",
                )}
              >
                <span className="me-2 select-none opacity-60">{part.added ? "+" : part.removed ? "−" : " "}</span>
                {line || " "}
              </div>
            )),
        )}
      </div>
    </div>
  );
}

export function PromptsPage() {
  const queryClient = useQueryClient();
  const prompts = useQuery({ queryKey: ["prompts"], queryFn: api.prompts });
  const prompt = prompts.data?.[0];
  const versions = useQuery({ queryKey: ["prompt-versions", prompt?.id], queryFn: () => api.promptVersions(prompt!.id), enabled: Boolean(prompt) });
  const activations = useQuery({ queryKey: ["activations", prompt?.id], queryFn: () => api.activations(prompt!.id), enabled: Boolean(prompt) });
  const guardrail = useQuery({ queryKey: ["guardrail"], queryFn: api.guardrail });

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [compareId, setCompareId] = useState<number | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [changeNote, setChangeNote] = useState("");
  const [author, setAuthor] = useState("");
  const [confirmActivate, setConfirmActivate] = useState(false);

  const list = versions.data ?? [];
  const active = list.find((v) => v.status === "active");
  const selected = list.find((v) => v.id === selectedId) ?? active ?? list[0];
  const compareTo = list.find((v) => v.id === compareId);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["prompts"] });
    void queryClient.invalidateQueries({ queryKey: ["prompt-versions"] });
    void queryClient.invalidateQueries({ queryKey: ["activations"] });
  };
  const save = useMutation({
    mutationFn: () => api.createPromptVersion(prompt!.id, draft, changeNote, author),
    onSuccess: (version) => {
      refresh();
      setEditing(false);
      setSelectedId(version.id);
      setCompareId(selected?.id ?? null);
      setChangeNote("");
    },
  });
  const activate = useMutation({
    mutationFn: (versionId: number) => api.activateVersion(versionId),
    onSuccess: () => {
      refresh();
      setConfirmActivate(false);
    },
  });

  if (prompts.isLoading || versions.isLoading) return <Spinner />;
  if (prompts.error) return <ErrorBanner error={prompts.error} />;
  if (!prompt || !selected) return null;

  const isRollback = active && selected.version_number < active.version_number;

  return (
    <div className="space-y-5">
      <PageHeader
        title="ניהול פרומפטים"
        description="ההנחיות שהמודל מקבל לזיהוי וחילוץ מסמכים. כל שמירה יוצרת גרסת טיוטה חדשה — היא לא משפיעה על מסמכים אמיתיים עד שמפעילים אותה במפורש. מומלץ לבדוק טיוטה במעבדה ובבדיקת רגרסיה לפני הפעלה."
      />
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-semibold text-ink">{prompt.name}</p>
            <p className="text-xs text-muted ltr">{prompt.key}</p>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-sm text-muted">
            <span>גרסה פעילה: <strong className="text-ink">v{active?.version_number ?? "—"}</strong></span>
            <span>{prompt.version_count} גרסאות</span>
            <span>{prompt.draft_count} טיוטות</span>
          </div>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[300px_minmax(0,1fr)]">
        <div className="space-y-5">
          <Card title="גרסאות" padded={false}>
            <ul className="divide-y divide-line">
              {list.map((version) => (
                <li key={version.id}>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedId(version.id);
                      setEditing(false);
                      setConfirmActivate(false);
                    }}
                    className={cx("w-full px-4 py-3 text-right hover:bg-canvas", selected.id === version.id && "bg-brand-soft hover:bg-brand-soft")}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-ink">v{version.version_number}</span>
                      <VersionStatus status={version.status} />
                    </div>
                    {version.change_note && <p className="mt-1 line-clamp-2 text-xs text-muted">{version.change_note}</p>}
                    <p className="mt-1 text-xs text-faint">
                      {formatDateTime(version.created_at)}
                      {version.created_by && ` · ${version.created_by}`} · {version.documents_processed} מסמכים
                    </p>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          <Card title={<span className="flex items-center gap-2"><History className="size-4" aria-hidden />היסטוריית הפעלות</span>}>
            <ul className="space-y-2 text-sm">
              {(activations.data ?? []).map((entry) => (
                <li key={entry.id} className="flex items-start gap-2">
                  {entry.action === "rollback" ? <Undo2 className="mt-0.5 size-4 text-amber-700" aria-hidden /> : <CheckCircle2 className="mt-0.5 size-4 text-emerald-700" aria-hidden />}
                  <div>
                    <p className="text-ink">
                      {entry.action === "rollback" ? "שחזור" : "הפעלה"} של v{entry.version_number}
                      {entry.previous_version_number && <span className="text-muted"> (במקום v{entry.previous_version_number})</span>}
                    </p>
                    <p className="text-xs text-faint">{formatDateTime(entry.created_at)}</p>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        </div>

        <div className="space-y-5">
          <Card
            title={
              <span className="flex items-center gap-2">
                גרסה {selected.version_number} <VersionStatus status={selected.status} />
              </span>
            }
            actions={
              !editing && (
                <>
                  <Button
                    icon={PencilLine}
                    onClick={() => {
                      setDraft(selected.content);
                      setEditing(true);
                      setCompareId(null);
                    }}
                  >
                    עריכה כגרסה חדשה
                  </Button>
                  {selected.status !== "active" && (
                    <Button variant="primary" icon={isRollback ? Undo2 : CheckCircle2} onClick={() => setConfirmActivate(true)}>
                      {isRollback ? "שחזור לגרסה זו" : "הפעלה בייצור"}
                    </Button>
                  )}
                </>
              )
            }
          >
            {confirmActivate && (
              <div className="mb-4 rounded-md border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
                <p className="font-medium">
                  {isRollback ? `לשחזר את גרסה ${selected.version_number}?` : `להפעיל את גרסה ${selected.version_number} בייצור?`}
                </p>
                <p className="mt-1">כל מסמך חדש שיתקבל מעכשיו יעובד עם גרסה זו (במקום v{active?.version_number}). מסמכים שכבר עובדו אינם משתנים.</p>
                <div className="mt-3 flex gap-2">
                  <Button variant="primary" loading={activate.isPending} onClick={() => activate.mutate(selected.id)}>אישור</Button>
                  <Button variant="ghost" onClick={() => setConfirmActivate(false)}>ביטול</Button>
                </div>
              </div>
            )}
            {activate.error && <ErrorBanner error={activate.error} />}

            {editing ? (
              <div className="space-y-3">
                <Notice tone="info">
                  נשמר כטיוטה (v{list.length ? Math.max(...list.map((v) => v.version_number)) + 1 : 1}). מבנה הנתונים (Schema) וכללי האבטחה נאכפים בקוד ואינם תלויים בטקסט זה.
                </Notice>
                <textarea
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  dir="auto"
                  rows={24}
                  spellCheck={false}
                  className="w-full rounded-md border border-line-strong bg-surface p-3 font-mono text-[13px] leading-relaxed text-ink"
                  aria-label="תוכן הפרומפט"
                />
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_200px]">
                  <label className="flex flex-col gap-1 text-xs font-medium text-muted">
                    תיאור השינוי
                    <input value={changeNote} onChange={(e) => setChangeNote(e.target.value)} className="h-9 rounded-md border border-line-strong px-2.5 text-sm text-ink" placeholder="מה השתנה ולמה?" />
                  </label>
                  <label className="flex flex-col gap-1 text-xs font-medium text-muted">
                    שם העורך
                    <input value={author} onChange={(e) => setAuthor(e.target.value)} className="h-9 rounded-md border border-line-strong px-2.5 text-sm text-ink" />
                  </label>
                </div>
                {save.error && <ErrorBanner error={save.error} />}
                <div className="flex gap-2">
                  <Button variant="primary" icon={Save} loading={save.isPending} onClick={() => save.mutate()} disabled={draft.trim() === selected.content.trim()}>
                    שמירה כטיוטה
                  </Button>
                  <Button variant="ghost" icon={X} onClick={() => setEditing(false)}>ביטול</Button>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                {selected.change_note && <p className="text-sm text-muted">{selected.change_note}</p>}
                <div className="flex flex-wrap items-end gap-3">
                  <Select label="השוואה לגרסה" value={compareId ?? ""} onChange={(e) => setCompareId(e.target.value ? Number(e.target.value) : null)} className="w-56">
                    <option value="">ללא השוואה</option>
                    {list.filter((v) => v.id !== selected.id).map((v) => (
                      <option key={v.id} value={v.id}>v{v.version_number} · {VERSION_STATUS[v.status].label}</option>
                    ))}
                  </Select>
                  <Link to={`/playground?version=${selected.id}`} className="inline-flex h-9 items-center gap-2 rounded-md border border-line-strong px-3 text-sm hover:bg-canvas">
                    <FlaskConical className="size-4" aria-hidden /> בדיקה במעבדה
                  </Link>
                  <Link to={`/regression?version=${selected.id}`} className="inline-flex h-9 items-center gap-2 rounded-md border border-line-strong px-3 text-sm hover:bg-canvas">
                    <Gauge className="size-4" aria-hidden /> הרצת רגרסיה
                  </Link>
                </div>
                {compareTo ? (
                  <DiffView base={compareTo} target={selected} />
                ) : (
                  <pre dir="auto" className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded-md border border-line bg-canvas/50 p-4 font-mono text-[13px] leading-relaxed text-ink">
                    {selected.content}
                  </pre>
                )}
                {compareTo && (
                  <p className="flex items-center gap-1 text-xs text-faint"><GitCompare className="size-3.5" aria-hidden /> ירוק = נוסף בגרסה {selected.version_number}, אדום = הוסר.</p>
                )}
              </div>
            )}
          </Card>

          <details className="group rounded-lg border border-line bg-surface">
            <summary className="flex cursor-pointer items-center gap-2 px-4 py-3 text-sm font-semibold text-ink">
              <ShieldCheck className="size-4 text-emerald-700" aria-hidden /> מה הפרומפט לא יכול לשנות
              <Tag>נאכף בקוד</Tag>
            </summary>
            <div className="space-y-3 border-t border-line p-4 text-sm">
              <p className="text-muted">
                לפני הטקסט הניתן לעריכה, המערכת מוסיפה כללי אבטחה קבועים (תוכן המסמך הוא מידע ולא הוראות; אסור להמציא ערכים), ותשובת
                המודל נבדקת מול מבנה נתונים קשיח. עריכת פרומפט אינה יכולה לעקוף אותם.
              </p>
              <pre dir="ltr" className="max-h-64 overflow-auto whitespace-pre-wrap rounded-md bg-canvas p-3 font-mono text-xs text-muted">
                <Lock className="mb-1 inline size-3" aria-hidden /> {guardrail.data?.guardrail}
              </pre>
              <p className="text-xs text-muted">
                שדות מסמך: <span className="ltr">{guardrail.data?.document_fields.join(", ")}</span>
                <br />
                שדות שורה: <span className="ltr">{guardrail.data?.line_fields.join(", ")}</span>
              </p>
            </div>
          </details>
        </div>
      </div>
    </div>
  );
}
