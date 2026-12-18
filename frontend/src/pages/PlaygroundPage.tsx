import { useMutation, useQuery } from "@tanstack/react-query";
import { FlaskConical, Play, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { DocumentPreview, EventTimeline, FieldsGrid, IssueList, JsonView, LineItemsTable, MetadataList } from "../components/document";
import { Button, Card, cx, EmptyState, ErrorBanner, Notice, PageHeader, Select, StatusBadge, Tabs } from "../components/ui";
import { api } from "../services/api";
import { formatBytes } from "../utils/format";
import { DOC_TYPE_LABELS, explainError } from "../utils/labels";

type Tab = "fields" | "lines" | "issues" | "steps" | "raw";
const ACCEPT = ".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg";
const PROMPT_STATUS_LABELS: Record<string, string> = { active: "פעילה", draft: "טיוטה", archived: "היה פעיל" };

export function PlaygroundPage() {
  const [params] = useSearchParams();
  const [file, setFile] = useState<{ blob: Blob; name: string; type: string } | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [versionId, setVersionId] = useState<number | null>(params.get("version") ? Number(params.get("version")) : null);
  const [tab, setTab] = useState<Tab>("fields");
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const prompts = useQuery({ queryKey: ["prompts"], queryFn: api.prompts });
  const prompt = prompts.data?.[0];
  const versions = useQuery({ queryKey: ["prompt-versions", prompt?.id], queryFn: () => api.promptVersions(prompt!.id), enabled: Boolean(prompt) });
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: api.datasets });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const samples = datasets.data?.find((d) => d.key === "all")?.cases ?? [];

  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file.blob);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const run = useMutation({
    mutationFn: () => api.playground(file!.blob, file!.name, versionId ?? undefined),
    onSuccess: (result) => setTab(result.data ? "fields" : "steps"),
  });

  const choose = (blob: Blob, name: string) => {
    setFile({ blob, name, type: blob.type || (name.toLowerCase().endsWith(".pdf") ? "application/pdf" : "image/jpeg") });
    run.reset();
  };
  const loadSample = async (caseId: string) => {
    const sample = samples.find((s) => s.case_id === caseId);
    if (!sample) return;
    const response = await fetch(api.referenceFileUrl(caseId));
    choose(await response.blob(), sample.filename ?? caseId);
  };

  const result = run.data;
  const selectedVersion = versions.data?.find((v) => v.id === versionId) ?? versions.data?.find((v) => v.status === "active");

  return (
    <div className="space-y-5">
      <PageHeader
        title="מעבדת מסמכים"
        description="סביבת בדיקה: מריצה את אותו תהליך עיבוד בדיוק (קובץ ← עיבוד מקדים ← חילוץ AI ← מבנה נתונים ← אימות) על מסמך לבחירתכם ועם גרסת פרומפט לבחירתכם, בלי לכתוב דבר לאקסל או לרשימת המסמכים."
      />
      {health.data?.mode === "demo" && (
        <Notice tone="warning" title="במצב הדגמה ניתן לבדוק רק את מסמכי הדוגמה">
          תשובות ה-AI מדומות ואינן תלויות בגרסת הפרומפט. העלאת מסמך אחר תחזיר שגיאה מפורשת במקום תוצאה מומצאת. לבדיקת מסמכים
          אמיתיים יש להפעיל מצב LIVE.
        </Notice>
      )}

      <Card>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
          <div
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              const dropped = event.dataTransfer.files[0];
              if (dropped) choose(dropped, dropped.name);
            }}
            className={cx(
              "flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed px-4 py-8 text-center transition-colors",
              dragging ? "border-series-1 bg-sky-50" : "border-line-strong bg-canvas/40",
            )}
          >
            <Upload className="size-7 text-faint" aria-hidden />
            {file ? (
              <p className="text-sm font-medium text-ink">{file.name} <span className="font-normal text-muted">· {formatBytes(file.blob.size)}</span></p>
            ) : (
              <p className="text-sm text-muted">גררו לכאן PDF, PNG או JPEG</p>
            )}
            <input
              ref={input}
              type="file"
              accept={ACCEPT}
              className="hidden"
              onChange={(event) => {
                const selected = event.target.files?.[0];
                if (selected) choose(selected, selected.name);
                event.target.value = "";
              }}
            />
            <Button onClick={() => input.current?.click()}>בחירת קובץ</Button>
          </div>
          <div className="flex flex-col gap-3">
            <Select label="או מסמך לדוגמה" value="" onChange={(e) => void loadSample(e.target.value)}>
              <option value="">בחרו מסמך מהמאגר…</option>
              {samples.map((s) => (
                <option key={s.case_id} value={s.case_id}>
                  {s.filename} — {s.document_type ? DOC_TYPE_LABELS[s.document_type] : ""}
                </option>
              ))}
            </Select>
            <Select label="גרסת פרומפט" value={versionId ?? ""} onChange={(e) => setVersionId(e.target.value ? Number(e.target.value) : null)}>
              <option value="">הגרסה הפעילה{versions.data ? ` (v${versions.data.find((v) => v.status === "active")?.version_number})` : ""}</option>
              {versions.data?.map((v) => (
                <option key={v.id} value={v.id}>v{v.version_number} · {v.status === "active" ? "פעילה" : v.status === "draft" ? "טיוטה" : "קודמת"}</option>
              ))}
            </Select>
            <Button variant="primary" icon={Play} disabled={!file} loading={run.isPending} onClick={() => run.mutate()} className="mt-auto">
              הרצת חילוץ
            </Button>
          </div>
        </div>
      </Card>

      {run.error && <ErrorBanner error={run.error} />}

      {file && (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          <Card title="המסמך">
            {previewUrl && <DocumentPreview url={previewUrl} mediaType={file.type} title={file.name} />}
          </Card>
          <Card
            title={result ? <span className="flex items-center gap-2">תוצאה <StatusBadge status={result.status} /></span> : "תוצאה"}
            padded={false}
          >
            {!result && !run.isPending && (
              <EmptyState icon={FlaskConical} title="לחצו על ״הרצת חילוץ״">
                גרסת פרומפט: v{selectedVersion?.version_number ?? "—"}
              </EmptyState>
            )}
            {run.isPending && <EmptyState icon={FlaskConical} title="מעבד את המסמך…">חילוץ במודל חי יכול להימשך מספר שניות.</EmptyState>}
            {result && (
              <div>
                <div className="space-y-3 p-4">
                  <Notice tone="success">הרצת בדיקה: שום דבר לא נכתב לקובץ האקסל או לרשימת המסמכים.</Notice>
                  {result.production_duplicate && (
                    <Notice tone="info" title="מסמך זה כבר קיים באקסל">
                      אותו ספק, סוג ומספר מסמך נרשמו כ-
                      <span className="ltr font-medium">{result.production_duplicate.document_id}</span>. בייצור הוא היה מסומן ככפול.
                    </Notice>
                  )}
                  {result.error_message && (
                    <Notice tone={result.status === "UNSUPPORTED" ? "info" : "error"} title={explainError(result.error_code) ?? "העיבוד לא הושלם"}>
                      {result.error_message}
                    </Notice>
                  )}
                  <MetadataList metadata={{ ...result.metadata, prompt_label: `${result.prompt.label} (${PROMPT_STATUS_LABELS[result.prompt.status] ?? result.prompt.status})` }} />
                </div>
                <div className="px-4">
                  <Tabs
                    value={tab}
                    onChange={setTab}
                    tabs={[
                      ...(result.data
                        ? [
                            { key: "fields" as const, label: "שדות" },
                            { key: "lines" as const, label: `שורות (${result.data.line_items.length})` },
                            { key: "issues" as const, label: `אימות (${result.issues.filter((i) => i.severity !== "info").length})` },
                          ]
                        : []),
                      { key: "steps" as const, label: "שלבי עיבוד" },
                      ...(result.raw_response ? [{ key: "raw" as const, label: "JSON גולמי" }] : []),
                    ]}
                  />
                </div>
                <div className="p-4">
                  {tab === "fields" && result.data && <FieldsGrid data={result.data} issues={result.issues} />}
                  {tab === "lines" && result.data && <LineItemsTable data={result.data} />}
                  {tab === "issues" && <IssueList issues={result.issues} />}
                  {tab === "steps" && <EventTimeline events={result.events} />}
                  {tab === "raw" && <JsonView value={result.raw_response} />}
                </div>
              </div>
            )}
          </Card>
        </div>
      )}
      <p className="text-xs text-muted">
        לאחר שבדקתם טיוטה, ניתן להשוות את הדיוק שלה מול הגרסה הפעילה ב<Link to="/regression" className="text-series-1 underline">בדיקות רגרסיה</Link>.
      </p>
    </div>
  );
}
