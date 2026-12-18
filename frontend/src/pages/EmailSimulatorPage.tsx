import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Eye, FileUp, Inbox, Mail, Paperclip, Send, SendHorizonal, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { DocumentPreview } from "../components/document";
import { Button, Card, cx, EmptyState, ErrorBanner, Notice, PageHeader, Spinner, StatusBadge, Tag } from "../components/ui";
import { api } from "../services/api";
import type { DocumentStatus, EmailExample, EmailRecord } from "../types/api";
import { formatBytes, formatDateTime } from "../utils/format";

const PIPELINE: { status: DocumentStatus; label: string }[] = [
  { status: "RECEIVED", label: "התקבל" },
  { status: "PROCESSING", label: "עיבוד וחילוץ AI" },
  { status: "EXTRACTED", label: "אימות" },
  { status: "VALIDATED", label: "רישום באקסל" },
  { status: "COMPLETED", label: "נקלט" },
];
const ORDER: DocumentStatus[] = ["RECEIVED", "PROCESSING", "EXTRACTED", "VALIDATED", "COMPLETED"];

function senderName(sender: string | null): string {
  if (!sender) return "—";
  const match = /^"?([^"<]+)"?\s*</.exec(sender);
  return (match?.[1] ?? sender).trim();
}

function PipelineSteps({ status }: { status: DocumentStatus }) {
  const reached = ORDER.indexOf(status);
  const terminalOther = reached === -1;
  return (
    <ol className="flex flex-wrap items-center gap-1 text-xs">
      {PIPELINE.map((step, index) => {
        const done = !terminalOther && index <= reached;
        const current = !terminalOther && index === reached && status !== "COMPLETED";
        return (
          <li key={step.status} className="flex items-center gap-1">
            <span
              className={cx(
                "rounded-full px-2 py-0.5",
                done ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200" : "bg-canvas text-faint",
                current && "animate-pulse",
              )}
            >
              {step.label}
            </span>
            {index < PIPELINE.length - 1 && <ArrowLeft className="size-3 text-faint" aria-hidden />}
          </li>
        );
      })}
    </ol>
  );
}

function IngestionResult({ emailId }: { emailId: number }) {
  const queryClient = useQueryClient();
  const { data: email, error } = useQuery({
    queryKey: ["email", emailId],
    queryFn: () => api.email(emailId),
    refetchInterval: (query) => (query.state.data?.status === "COMPLETED" ? false : 700),
  });
  useEffect(() => {
    if (email?.status === "COMPLETED") {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      void queryClient.invalidateQueries({ queryKey: ["analytics"] });
      void queryClient.invalidateQueries({ queryKey: ["health"] });
      void queryClient.invalidateQueries({ queryKey: ["emails"] });
    }
  }, [email?.status, queryClient]);
  if (error) return <ErrorBanner error={error} />;
  if (!email) return <Spinner label="שולח…" />;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <p className="text-muted">
          הודעה #{email.id} נקלטה · <span className="ltr">{email.message_id}</span>
        </p>
        {email.status === "PROCESSING" ? (
          <span className="text-sky-800">מעבד קבצים מצורפים…</span>
        ) : (
          <span className="text-emerald-800">העיבוד הסתיים</span>
        )}
      </div>
      {email.duplicate_of_email_id && (
        <Notice tone="warning" title="הודעה זו כבר התקבלה בעבר">
          אותו Message-ID או תוכן זהה נקלט כהודעה #{email.duplicate_of_email_id}. הקבצים נבדקו לכפילות ולא נרשמו שוב באקסל.
        </Notice>
      )}
      <ul className="divide-y divide-line rounded-md border border-line">
        {email.attachments.map((attachment) => (
          <li key={attachment.position} className="space-y-2 px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-2">
                <Paperclip className="size-4 shrink-0 text-faint" aria-hidden />
                <span className="truncate font-medium">{attachment.filename}</span>
                <span className="text-xs text-faint">{formatBytes(attachment.size_bytes)}</span>
              </div>
              {attachment.accepted && attachment.document_status ? (
                <div className="flex items-center gap-2">
                  <StatusBadge status={attachment.document_status} />
                  {attachment.document_id && (
                    <Link to={`/documents/${attachment.document_id}`} className="text-sm font-medium text-series-1 hover:underline">
                      פתיחת המסמך {attachment.document_public_id}
                    </Link>
                  )}
                </div>
              ) : (
                <Tag>לא עובד</Tag>
              )}
            </div>
            {attachment.accepted && attachment.document_status ? (
              <PipelineSteps status={attachment.document_status} />
            ) : (
              <p className="text-sm text-muted">{attachment.ignore_reason}</p>
            )}
          </li>
        ))}
        {email.attachments.length === 0 && <li className="px-4 py-3 text-sm text-muted">אין קבצים מצורפים בהודעה</li>}
      </ul>
    </div>
  );
}

function PreviewModal({ url, mediaType, title, onClose }: { url: string; mediaType: string; title: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-6" role="dialog" aria-modal="true" aria-label={title} onClick={onClose}>
      <div className="w-full max-w-4xl rounded-lg bg-surface p-4 shadow-xl" onClick={(event) => event.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between">
          <p className="font-medium">{title}</p>
          <Button variant="ghost" icon={X} onClick={onClose} aria-label="סגירה" />
        </div>
        <DocumentPreview url={url} mediaType={mediaType} title={title} />
      </div>
    </div>
  );
}

function EmailView({ example, onSend, sending }: { example: EmailExample; onSend: () => void; sending: boolean }) {
  const [preview, setPreview] = useState<{ url: string; mediaType: string; title: string } | null>(null);
  return (
    <div className="space-y-4">
      <div className="space-y-1.5 border-b border-line pb-4 text-sm">
        <h2 className="text-lg font-semibold text-ink">{example.subject}</h2>
        <p><span className="inline-block w-16 text-muted">מאת</span>{example.sender}</p>
        <p><span className="inline-block w-16 text-muted">אל</span><span className="ltr">{example.recipients}</span></p>
        <p><span className="inline-block w-16 text-muted">תאריך</span>{formatDateTime(example.sent_at)}</p>
        <p className="text-xs text-faint"><span className="inline-block w-16">Message-ID</span><span className="ltr">{example.message_id}</span></p>
      </div>
      <div className="whitespace-pre-wrap rounded-md bg-canvas/60 p-4 text-sm leading-relaxed text-ink">{example.body_text}</div>
      <div>
        <p className="mb-2 text-xs font-semibold text-muted">קבצים מצורפים ({example.attachments.length})</p>
        <ul className="flex flex-wrap gap-2">
          {example.attachments.map((attachment) => (
            <li key={attachment.position} className="flex items-center gap-2 rounded-md border border-line bg-surface px-3 py-2 text-sm">
              <Paperclip className="size-4 text-faint" aria-hidden />
              <span>{attachment.filename ?? "(תמונה מוטמעת בגוף ההודעה)"}</span>
              <span className="text-xs text-faint ltr">{attachment.content_type.split("/")[1]?.slice(0, 18)} · {formatBytes(attachment.size_bytes)}</span>
              {attachment.previewable && (
                <button
                  type="button"
                  className="inline-flex items-center gap-1 text-xs font-medium text-series-1 hover:underline"
                  onClick={() =>
                    setPreview({
                      url: api.exampleAttachmentUrl(example.key, attachment.position),
                      mediaType: attachment.content_type.startsWith("image/") ? attachment.content_type : "application/pdf",
                      title: attachment.filename ?? "",
                    })
                  }
                >
                  <Eye className="size-3.5" aria-hidden /> תצוגה
                </button>
              )}
            </li>
          ))}
        </ul>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="primary" icon={Send} onClick={onSend} loading={sending}>
          שליחת ההודעה למערכת
        </Button>
        <a href={`/api/emails/examples/${example.key}/raw`} className="text-sm text-muted hover:text-ink hover:underline">
          הורדת קובץ ה-.eml המקורי
        </a>
      </div>
      {preview && <PreviewModal {...preview} onClose={() => setPreview(null)} />}
    </div>
  );
}

function RecentEmails() {
  const { data } = useQuery({ queryKey: ["emails"], queryFn: () => api.emails(15), refetchInterval: 5_000 });
  if (!data || data.length === 0) return null;
  return (
    <Card title="הודעות שנקלטו לאחרונה" padded={false}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-canvas text-xs text-muted">
            <tr>
              <th className="px-4 py-2 text-right font-medium">#</th>
              <th className="px-4 py-2 text-right font-medium">נושא</th>
              <th className="px-4 py-2 text-right font-medium">שולח</th>
              <th className="px-4 py-2 text-right font-medium">התקבלה</th>
              <th className="px-4 py-2 text-right font-medium">קבצים</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data.map((email: EmailRecord) => (
              <tr key={email.id}>
                <td className="px-4 py-2 text-faint tabular">{email.id}</td>
                <td className="px-4 py-2">{email.subject}</td>
                <td className="px-4 py-2 text-muted">{senderName(email.sender)}</td>
                <td className="px-4 py-2 text-muted">{formatDateTime(email.received_at)}</td>
                <td className="px-4 py-2">
                  <div className="flex flex-wrap gap-1">
                    {email.attachments.map((a) =>
                      a.accepted && a.document_status ? (
                        <Link key={a.position} to={`/documents/${a.document_id}`}><StatusBadge status={a.document_status} /></Link>
                      ) : (
                        <Tag key={a.position}>לא עובד</Tag>
                      ),
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function EmailSimulatorPage() {
  const { data: examples, isLoading, error } = useQuery({ queryKey: ["email-examples"], queryFn: api.emailExamples });
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [resultId, setResultId] = useState<number | null>(null);
  const [batch, setBatch] = useState<{ sent: number; total: number } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const selected = examples?.find((e) => e.key === (selectedKey ?? examples[0]?.key)) ?? null;

  const send = useMutation({
    mutationFn: async (example: EmailExample) => api.ingestEmail(await api.exampleRaw(example.key), `${example.key}.eml`, "simulator"),
    onSuccess: (email) => setResultId(email.id),
  });
  const upload = useMutation({
    mutationFn: (file: File) => api.ingestEmail(file, file.name, "upload"),
    onSuccess: (email) => setResultId(email.id),
  });
  const sendAll = useMutation({
    mutationFn: async (list: EmailExample[]) => {
      setBatch({ sent: 0, total: list.length });
      for (const [index, example] of list.entries()) {
        await api.ingestEmail(await api.exampleRaw(example.key), `${example.key}.eml`, "simulator");
        setBatch({ sent: index + 1, total: list.length });
      }
    },
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title='סימולטור דוא"ל'
        description={
          <>
            תיבת הדואר של מחלקת הכספים. כל הודעה היא קובץ ‎.eml‎ אמיתי (RFC 822 / MIME) עם קבצים מצורפים, והיא נשלחת לאותה
            נקודת קליטה שמקבלת דואר אמיתי: <span className="ltr font-mono text-xs">POST /api/emails/ingest</span>
          </>
        }
        actions={
          <>
            <input
              ref={fileInput}
              type="file"
              accept=".eml,message/rfc822"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) upload.mutate(file);
                event.target.value = "";
              }}
            />
            <Button icon={FileUp} onClick={() => fileInput.current?.click()} loading={upload.isPending}>
              העלאת קובץ .eml
            </Button>
            <Button
              icon={SendHorizonal}
              onClick={() => examples && sendAll.mutate(examples)}
              loading={sendAll.isPending}
              disabled={!examples?.length}
              title="שולח את כל הודעות הדוגמה, אחת אחרי השנייה"
            >
              {sendAll.isPending && batch ? `נשלחו ${batch.sent}/${batch.total}` : "שליחת כל הדוגמאות"}
            </Button>
          </>
        }
      />
      {sendAll.isSuccess && batch && (
        <Notice tone="success" title={`${batch.total} הודעות נשלחו לעיבוד`}>
          המסמכים מעובדים ברקע לפי הסדר. ניתן לעקוב בעמוד <Link className="font-medium underline" to="/documents">מסמכים</Link> ובלוח הבקרה.
        </Notice>
      )}
      {(send.error || upload.error || sendAll.error) && <ErrorBanner error={send.error ?? upload.error ?? sendAll.error} />}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[360px_minmax(0,1fr)]">
        <Card title={<span className="flex items-center gap-2"><Inbox className="size-4" aria-hidden /> דואר נכנס (דוגמאות)</span>} padded={false}>
          {isLoading && <Spinner />}
          {error && <div className="p-4"><ErrorBanner error={error} /></div>}
          <ul className="max-h-[70vh] divide-y divide-line overflow-y-auto">
            {examples?.map((example) => (
              <li key={example.key}>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedKey(example.key);
                    setResultId(null);
                  }}
                  className={cx(
                    "w-full px-4 py-3 text-right transition-colors hover:bg-canvas",
                    selected?.key === example.key && "bg-brand-soft hover:bg-brand-soft",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-medium text-ink">{senderName(example.sender)}</span>
                    <span className="shrink-0 text-xs text-faint">{formatDateTime(example.sent_at).split(",")[0]}</span>
                  </div>
                  <p className="truncate text-sm text-ink/90">{example.subject}</p>
                  <div className="mt-1 flex items-center gap-2 text-xs text-muted">
                    <Paperclip className="size-3" aria-hidden />
                    {example.attachments.length}
                    <span className="truncate">· {example.title}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </Card>

        <div className="space-y-5">
          <Card>
            {selected ? (
              <EmailView example={selected} onSend={() => send.mutate(selected)} sending={send.isPending} />
            ) : (
              !isLoading && <EmptyState icon={Mail} title="אין הודעות לדוגמה" />
            )}
          </Card>
          {resultId !== null && (
            <Card title="תוצאת הקליטה והעיבוד">
              <IngestionResult emailId={resultId} />
            </Card>
          )}
          {selected && (
            <p className="text-xs text-muted">
              תרחיש: {selected.scenario}
              {selected.tags.length > 0 && " · "}
              {selected.tags.join(", ")}
            </p>
          )}
        </div>
      </div>
      <RecentEmails />
    </div>
  );
}
