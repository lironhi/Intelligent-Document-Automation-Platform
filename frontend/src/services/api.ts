import type {
  Activation,
  Dataset,
  DeleteResult,
  DeliveryNotesAnalytics,
  DocumentDetail,
  DocumentList,
  DocumentSummary,
  EmailExample,
  EmailRecord,
  ExtractedData,
  FilterOptions,
  Health,
  MonthRow,
  PlaygroundResult,
  PriceTrends,
  Prompt,
  PromptVersion,
  RegressionRun,
  RegressionRunDetail,
  SiteRow,
  Summary,
  SupplierRow,
  Comparison,
} from "../types/api";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError(0, "network_error", "השרת אינו זמין. ודאו שהשירות פועל ונסו שוב.");
  }
  if (!response.ok) {
    let code = `http_${response.status}`;
    let message = response.statusText || "Request failed";
    let details: Record<string, unknown> = {};
    try {
      const body = (await response.json()) as { error?: { code: string; message: string; details?: Record<string, unknown> } };
      if (body.error) {
        code = body.error.code;
        message = body.error.message;
        details = body.error.details ?? {};
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, code, message, details);
  }
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return (await (await send(path, init)).json()) as T;
}

/** Fetches a file and hands it to the browser as a download; errors surface as ApiError instead of a JSON page. */
async function download(path: string, fallbackName: string): Promise<string> {
  const response = await send(path);
  const blob = await response.blob();
  const filename = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ?? fallbackName;
  const href = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = href;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10_000);
  return filename;
}

function json(body: unknown): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export type AnalyticsQuery = Partial<
  Record<"date_from" | "date_to" | "supplier" | "site" | "document_type" | "file_type" | "product", string>
>;

function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export const api = {
  health: () => request<Health>("/api/health"),

  // Emails
  emailExamples: () => request<EmailExample[]>("/api/emails/examples"),
  exampleRaw: async (key: string): Promise<Blob> => {
    const response = await fetch(`/api/emails/examples/${encodeURIComponent(key)}/raw`);
    if (!response.ok) throw new ApiError(response.status, "example_not_found", "קובץ הדוגמה לא נמצא");
    return response.blob();
  },
  exampleAttachmentUrl: (key: string, position: number) =>
    `/api/emails/examples/${encodeURIComponent(key)}/attachments/${position}`,
  ingestEmail: (file: Blob, filename: string, source: "upload" | "simulator") => {
    const form = new FormData();
    form.append("file", file, filename);
    return request<EmailRecord>(`/api/emails/ingest${qs({ wait: false, source })}`, { method: "POST", body: form });
  },
  email: (id: number) => request<EmailRecord>(`/api/emails/${id}`),
  emails: (limit = 20) => request<EmailRecord[]>(`/api/emails${qs({ limit })}`),

  // Documents
  documents: (params: { q?: string; status?: string; document_type?: string; sort?: string; order?: string }) =>
    request<DocumentList>(`/api/documents${qs(params)}`),
  document: (id: number) => request<DocumentDetail>(`/api/documents/${id}`),
  documentFileUrl: (id: number) => `/api/documents/${id}/file`,
  reviewDocument: (id: number, data: ExtractedData, note: string, acceptWithErrors: boolean) =>
    request<{ status: string; issues: unknown[] }>(
      `/api/documents/${id}/review`,
      json({ data, note: note || null, accept_with_errors: acceptWithErrors }),
    ),
  /** Permanent: Excel rows, processing records, stored files and emails left without documents. */
  deleteDocuments: (ids: number[]) => request<DeleteResult>("/api/documents/delete", json({ document_ids: ids })),
  retryDocument: (id: number) => request<DocumentDetail>(`/api/documents/${id}/retry${qs({ wait: false })}`, { method: "POST" }),

  // Prompts
  prompts: () => request<Prompt[]>("/api/prompts"),
  promptVersions: (promptId: number) => request<PromptVersion[]>(`/api/prompts/${promptId}/versions`),
  createPromptVersion: (promptId: number, content: string, changeNote: string, createdBy: string) =>
    request<PromptVersion>(
      `/api/prompts/${promptId}/versions`,
      json({ content, change_note: changeNote || null, created_by: createdBy || null }),
    ),
  activateVersion: (versionId: number) => request<PromptVersion>(`/api/prompts/versions/${versionId}/activate`, { method: "POST" }),
  activations: (promptId: number) => request<Activation[]>(`/api/prompts/${promptId}/activations`),
  guardrail: () => request<{ guardrail: string; document_fields: string[]; line_fields: string[] }>("/api/prompts/guardrail"),

  // Playground
  playground: (file: Blob, filename: string, promptVersionId?: number) => {
    const form = new FormData();
    form.append("file", file, filename);
    if (promptVersionId) form.append("prompt_version_id", String(promptVersionId));
    return request<PlaygroundResult>("/api/playground/extract", { method: "POST", body: form });
  },
  referenceFileUrl: (caseId: string) => `/api/regression/cases/${encodeURIComponent(caseId)}/file`,

  // Regression
  datasets: () => request<Dataset[]>("/api/regression/datasets"),
  runs: () => request<RegressionRun[]>("/api/regression/runs"),
  run: (id: number) => request<RegressionRunDetail>(`/api/regression/runs/${id}`),
  startRun: (promptVersionId: number, datasetKey: string) =>
    request<RegressionRun>("/api/regression/runs", json({ prompt_version_id: promptVersionId, dataset_key: datasetKey })),
  compareRuns: (base: number, candidate: number) => request<Comparison>(`/api/regression/compare${qs({ base, candidate })}`),

  // Analytics
  summary: (q: AnalyticsQuery) => request<Summary>(`/api/analytics/summary${qs(q)}`),
  suppliers: (q: AnalyticsQuery) => request<SupplierRow[]>(`/api/analytics/suppliers${qs(q)}`),
  sites: (q: AnalyticsQuery) => request<SiteRow[]>(`/api/analytics/sites${qs(q)}`),
  monthly: (q: AnalyticsQuery) => request<MonthRow[]>(`/api/analytics/monthly${qs(q)}`),
  priceTrends: (q: AnalyticsQuery) => request<PriceTrends>(`/api/analytics/price-trends${qs(q)}`),
  deliveryNotes: (q: AnalyticsQuery) => request<DeliveryNotesAnalytics>(`/api/analytics/delivery-notes${qs(q)}`),
  filterOptions: () => request<FilterOptions>("/api/analytics/filters"),
  recent: () => request<DocumentSummary[]>("/api/analytics/recent"),

  // Excel
  /** The cumulative workbook itself (the source of truth). */
  downloadLedger: () => download("/api/excel/download", "financial_documents.xlsx"),
  /** A new workbook with only the rows that match the filters, plus a Summary sheet. */
  downloadExtract: (q: AnalyticsQuery) => download(`/api/excel/export${qs(q)}`, "financial_documents_extract.xlsx"),
};
