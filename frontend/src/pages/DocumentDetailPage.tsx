import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Download, FileSpreadsheet, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { DocumentPreview, EventTimeline, FieldsGrid, IssueList, JsonView, LineItemsTable, MetadataList, UNREADABLE_FILE_CODES } from "../components/document";
import { Button, Card, ErrorBanner, Notice, Spinner, StatusBadge, Tabs } from "../components/ui";
import { ReviewForm } from "../features/ReviewForm";
import { api } from "../services/api";
import type { DocumentDetail } from "../types/api";
import { formatBytes, formatDateTime } from "../utils/format";
import { explainError, STATUS_HELP } from "../utils/labels";

type Tab = "review" | "fields" | "lines" | "issues" | "history" | "raw";
const IN_FLIGHT = new Set(["RECEIVED", "PROCESSING", "EXTRACTED", "VALIDATED"]);

function StatusExplanation({ doc }: { doc: DocumentDetail }) {
  const errors = doc.issues.filter((i) => i.severity === "error");
  switch (doc.status) {
    case "COMPLETED":
      return (
        <Notice tone="success" title="המסמך נקלט בקובץ האקסל">
          נרשם ב-{formatDateTime(doc.excel_committed_at)}
          {doc.reviewed_at && ` · אושר ידנית ב-${formatDateTime(doc.reviewed_at)}`}. הנתונים המוצגים נקראים מקובץ האקסל (מקור האמת).
        </Notice>
      );
    case "NEEDS_REVIEW":
      return (
        <Notice tone="warning" title={`המסמך לא נרשם אוטומטית — ${errors.length} בעיות חוסמות`}>
          <ul className="list-disc ps-5">{errors.slice(0, 4).map((issue, i) => <li key={i}>{issue.message}</li>)}</ul>
        </Notice>
      );
    case "FAILED":
      return (
        <Notice tone="error" title={explainError(doc.error_code) ?? "העיבוד נכשל"}>
          {explainError(doc.error_code) ? (
            <span className="text-xs text-red-800/80">
              פרטים טכניים: <span dir="ltr">{doc.error_message}</span>
            </span>
          ) : (
            <span className="text-red-800/90">{doc.error_message}</span>
          )}
        </Notice>
      );
    case "DUPLICATE":
      return (
        <Notice tone="info" title="מסמך כפול — לא נרשם שוב">
          {doc.duplicate_reason}{" "}
          {doc.duplicate_of && (
            <Link className="font-medium underline" to={`/documents/${doc.duplicate_of.id}`}>
              מעבר למסמך המקורי {doc.duplicate_of.public_id}
            </Link>
          )}
        </Notice>
      );
    case "UNSUPPORTED":
      return <Notice tone="info" title="המסמך אינו חשבונית או תעודת משלוח">{explainError(doc.error_code) ?? doc.error_message}</Notice>;
    default:
      return <Notice tone="info" title={STATUS_HELP[doc.status]} />;
  }
}

export function DocumentDetailPage() {
  const id = Number(useParams().id);
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<Tab | null>(null);
  const { data: doc, isLoading, error } = useQuery({
    queryKey: ["document", id],
    queryFn: () => api.document(id),
    enabled: Number.isFinite(id),
    refetchInterval: (q) => (q.state.data && IN_FLIGHT.has(q.state.data.status) ? 1000 : false),
  });
  const retry = useMutation({
    mutationFn: () => api.retryDocument(id),
    onSuccess: () => void queryClient.invalidateQueries(),
  });

  if (isLoading) return <Spinner />;
  if (error || !doc) return <ErrorBanner error={error ?? new Error("Document not found")} />;

  const activeTab: Tab = tab ?? (doc.status === "NEEDS_REVIEW" && doc.data ? "review" : doc.data ? "fields" : "history");
  const tabs: { key: Tab; label: string }[] = [];
  if (doc.status === "NEEDS_REVIEW" && doc.data) tabs.push({ key: "review", label: "תיקון ואישור" });
  if (doc.data) {
    tabs.push({ key: "fields", label: "שדות שחולצו" });
    tabs.push({ key: "lines", label: `שורות מוצרים (${doc.data.line_items.length})` });
  }
  tabs.push({ key: "issues", label: `אימות (${doc.issues.filter((i) => i.severity !== "info").length})` });
  tabs.push({ key: "history", label: "היסטוריית עיבוד" });
  if (doc.raw_response) tabs.push({ key: "raw", label: "JSON גולמי" });

  return (
    <div className="space-y-5">
      <Link to="/documents" className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink">
        <ArrowRight className="size-4" aria-hidden /> חזרה לרשימת המסמכים
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-semibold"><span className="ltr">{doc.public_id}</span></h1>
            <StatusBadge status={doc.status} size="md" />
            {doc.data_source === "excel" && (
              <span className="inline-flex items-center gap-1 text-xs text-emerald-800"><FileSpreadsheet className="size-3.5" aria-hidden /> מקור: אקסל</span>
            )}
            {doc.data_source === "extraction_draft" && <span className="text-xs text-muted">מקור: טיוטת חילוץ (לא נרשמה באקסל)</span>}
          </div>
          <p className="mt-1 text-sm text-muted">
            {doc.original_filename} · {formatBytes(doc.size_bytes)}
            {doc.page_count ? ` · ${doc.page_count} עמודים` : ""} · התקבל {formatDateTime(doc.created_at)}
          </p>
          {doc.email && (
            <p className="mt-0.5 text-sm text-muted">
              מדוא"ל: {doc.email.subject} · {doc.email.sender}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <a href={api.documentFileUrl(doc.id)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-2 rounded-md border border-line-strong bg-surface px-3.5 py-2 text-sm font-medium hover:bg-canvas">
            <Download className="size-4" aria-hidden /> המסמך המקורי
          </a>
          {doc.status === "FAILED" && (
            <Button variant="primary" icon={RotateCcw} loading={retry.isPending} onClick={() => retry.mutate()}>
              ניסיון חוזר
            </Button>
          )}
        </div>
      </div>
      <StatusExplanation doc={doc} />
      {doc.notices.map((notice) => <Notice key={notice} tone="warning">{notice}</Notice>)}
      {retry.error && <ErrorBanner error={retry.error} />}

      <div className={activeTab === "review" ? "grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]" : "grid grid-cols-1 gap-5 xl:grid-cols-2"}>
        <Card title="פרטי המסמך" padded={false}>
          <div className="px-4 pt-2">
            <Tabs tabs={tabs} value={activeTab} onChange={setTab} />
          </div>
          <div className="p-4">
            {activeTab === "review" && doc.data && <ReviewForm key={doc.updated_at} documentId={doc.id} initial={doc.data} issues={doc.issues} />}
            {activeTab === "fields" && doc.data && <FieldsGrid data={doc.data} issues={doc.issues} />}
            {activeTab === "lines" && doc.data && <LineItemsTable data={doc.data} />}
            {activeTab === "issues" && <IssueList issues={doc.issues} />}
            {activeTab === "history" && (
              <div className="space-y-5">
                <MetadataList metadata={doc.metadata} />
                <EventTimeline events={doc.events} />
              </div>
            )}
            {activeTab === "raw" && <JsonView value={doc.raw_response} />}
          </div>
        </Card>
        <Card title="המסמך המקורי" className="self-start xl:sticky xl:top-4">
          <DocumentPreview
            url={api.documentFileUrl(doc.id)}
            mediaType={doc.content_type}
            title={doc.original_filename}
            unreadable={UNREADABLE_FILE_CODES.has(doc.error_code ?? "")}
          />
        </Card>
      </div>
    </div>
  );
}
