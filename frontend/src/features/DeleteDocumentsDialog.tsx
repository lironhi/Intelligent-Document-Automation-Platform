import { FileSpreadsheet, History, Mail, Trash2, type LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Modal } from "../components/Modal";
import { Button, ErrorBanner, StatusBadge, Tag } from "../components/ui";
import { api } from "../services/api";
import type { DeleteResult, DocumentSummary } from "../types/api";

export function countLabel(count: number): string {
  return count === 1 ? "מסמך אחד" : `${count} מסמכים`;
}

function Consequence({ icon: Icon, children }: { icon: LucideIcon; children: ReactNode }) {
  return (
    <li className="flex gap-2.5">
      <Icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
      <span>{children}</span>
    </li>
  );
}

/** Confirmation of a permanent deletion, listing what will be removed and where. */
export function DeleteDocumentsDialog({ documents, onClose, onDeleted }: {
  documents: DocumentSummary[];
  onClose: () => void;
  onDeleted: (result: DeleteResult) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const inExcel = documents.filter((d) => d.in_excel).length;

  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      onDeleted(await api.deleteDocuments(documents.map((d) => d.id)));
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  return (
    <Modal
      title={`מחיקת ${countLabel(documents.length)}`}
      description="המחיקה סופית ואי אפשר לבטל אותה."
      icon={Trash2}
      tone="danger"
      size="md"
      dismissable={!busy}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={busy}>ביטול</Button>
          <Button variant="danger" icon={Trash2} loading={busy} onClick={confirm}>מחיקה לצמיתות</Button>
        </>
      }
    >
      <ul className="max-h-52 divide-y divide-line overflow-y-auto rounded-lg border border-line">
        {documents.map((doc) => (
          <li key={doc.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
            <div className="min-w-0">
              <p className="truncate text-ink">
                <span className="ltr font-medium">{doc.public_id}</span>
                <span className="text-muted"> · {doc.supplier_name ?? doc.original_filename}</span>
              </p>
              {doc.document_number && <p className="text-xs text-faint">מספר <span className="ltr">{doc.document_number}</span></p>}
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              {doc.in_excel && <Tag tone="brand">באקסל</Tag>}
              <StatusBadge status={doc.status} />
            </div>
          </li>
        ))}
      </ul>

      <ul className="space-y-2 text-sm text-ink">
        {inExcel > 0 && (
          <Consequence icon={FileSpreadsheet}>
            {inExcel === 1 ? "השורה של מסמך אחד תוסר" : `השורות של ${inExcel} מסמכים יוסרו`} מקובץ האקסל, יחד עם שורות המוצרים. הגרסה
            הקודמת של הקובץ נשמרת כגיבוי (<span className="ltr">financial_documents.xlsx.bak</span>).
          </Consequence>
        )}
        <Consequence icon={History}>היסטוריית העיבוד, תוצאת ה-AI והקובץ המקורי יימחקו.</Consequence>
        <Consequence icon={Mail}>
          הודעת דוא"ל שלא יישאר בה אף מסמך תימחק גם היא, כך שאפשר יהיה לשלוח אותה שוב בלי שתסומן ככפולה.
        </Consequence>
      </ul>

      {error !== null && <ErrorBanner error={error} title="המחיקה נכשלה" />}
    </Modal>
  );
}
