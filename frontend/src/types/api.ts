// Types mirroring the backend API (see /api/docs for the OpenAPI schema).

export type DocumentStatus =
  | "RECEIVED"
  | "PROCESSING"
  | "EXTRACTED"
  | "VALIDATED"
  | "COMPLETED"
  | "NEEDS_REVIEW"
  | "DUPLICATE"
  | "UNSUPPORTED"
  | "FAILED";

export type DocumentType = "invoice" | "delivery_note" | "unknown";
export type Severity = "error" | "warning" | "info";

export interface Health {
  status: "ok" | "degraded";
  mode: "demo" | "live";
  ai: { provider: string; model: string; simulated: boolean; effort?: string; configuration_error?: string };
  live_ready: boolean;
  workbook: {
    exists: boolean;
    filename?: string;
    documents?: number;
    lines?: number;
    simulated_documents?: number;
    modified_at?: string;
    error?: string;
  };
  issues: string[];
  limits: { max_upload_mb: number; max_email_mb: number; max_pdf_pages: number; max_attachments_per_email: number };
}

export interface LineItem {
  line_number: number | null;
  product_name: string | null;
  product_code: string | null;
  description: string | null;
  quantity: string | null;
  unit_of_measure: string | null;
  unit_price: string | null;
  discount: string | null;
  line_total: string | null;
  vat_rate: string | null;
}

export interface ExtractedData {
  document_type: DocumentType;
  document_number: string | null;
  supplier_name: string | null;
  supplier_tax_id: string | null;
  customer_name: string | null;
  customer_tax_id: string | null;
  document_date: string | null;
  delivery_date: string | null;
  purchase_order_number: string | null;
  target_site: string | null;
  target_kitchen: string | null;
  currency: string | null;
  subtotal: string | null;
  discount: string | null;
  vat_rate: string | null;
  vat_amount: string | null;
  total_amount: string | null;
  line_items: LineItem[];
  extraction_warnings: string[];
}

export interface ValidationIssue {
  code: string;
  severity: Severity;
  message: string;
  field: string | null;
  expected: string | null;
  actual: string | null;
}

export interface ProcessingEvent {
  id?: number;
  step: string;
  status: "ok" | "info" | "warning" | "error";
  message: string;
  duration_ms: number | null;
  created_at?: string;
}

export interface DocumentSummary {
  id: number;
  public_id: string | null;
  status: DocumentStatus;
  document_type: DocumentType | null;
  original_filename: string;
  supplier_name: string | null;
  document_number: string | null;
  document_date: string | null;
  target_site: string | null;
  total_amount: string | null;
  currency: string | null;
  errors: number;
  warnings: number;
  error_message: string | null;
  error_code?: string | null;
  email_subject: string | null;
  created_at: string;
  in_excel: boolean;
  updated_at?: string;
}

export interface DeleteResult {
  deleted: string[];
  excel_rows_removed: number;
  emails_deleted: number;
}

export interface DocumentList {
  items: DocumentSummary[];
  total: number;
  status_counts: Partial<Record<DocumentStatus, number>>;
}

export interface DocumentMetadata {
  mode: string | null;
  provider: string | null;
  model: string | null;
  simulated: boolean | null;
  prompt_version_id: number | null;
  prompt_label: string | null;
  input_strategy: string | null;
  duration_ms: number | null;
  llm_duration_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_usd: string | null;
  sha256?: string;
  page_count?: number | null;
  text_layer?: string | null;
  provider_notes?: string[];
}

export interface DocumentDetail {
  id: number;
  public_id: string | null;
  status: DocumentStatus;
  document_type: DocumentType | null;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  page_count: number | null;
  created_at: string;
  updated_at: string;
  email: { id: number; subject: string | null; sender: string | null; message_id: string | null; sent_at: string | null } | null;
  data_source: "excel" | "extraction_draft" | null;
  data: ExtractedData | null;
  issues: ValidationIssue[];
  metadata: DocumentMetadata;
  duplicate_of: { id: number; public_id: string | null; status: DocumentStatus } | null;
  duplicate_reason: string | null;
  error_code: string | null;
  error_message: string | null;
  excel_committed_at: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  raw_response: Record<string, unknown> | null;
  events: ProcessingEvent[];
  notices: string[];
}

export interface Attachment {
  position: number;
  filename: string;
  content_type: string;
  size_bytes: number;
  accepted: boolean;
  ignore_reason: string | null;
  document_id: number | null;
  document_public_id: string | null;
  document_status: DocumentStatus | null;
}

export interface EmailRecord {
  id: number;
  message_id: string | null;
  sender: string | null;
  recipients: string | null;
  subject: string | null;
  sent_at: string | null;
  received_at: string;
  body_text: string | null;
  source: string;
  status: "PROCESSING" | "COMPLETED";
  duplicate_of_email_id: number | null;
  attachments: Attachment[];
}

export interface EmailExample {
  key: string;
  title: string;
  scenario: string;
  tags: string[];
  sender: string | null;
  recipients: string | null;
  subject: string | null;
  sent_at: string | null;
  message_id: string | null;
  body_text: string | null;
  attachments: { position: number; filename: string | null; content_type: string; size_bytes: number; previewable: boolean }[];
}

export interface PromptVersion {
  id: number;
  prompt_id: number;
  version_number: number;
  content: string;
  change_note: string | null;
  status: "draft" | "active" | "archived";
  created_by: string | null;
  created_at: string;
  activated_at: string | null;
  documents_processed: number;
}

export interface Prompt {
  id: number;
  key: string;
  name: string;
  description: string | null;
  active_version: PromptVersion | null;
  version_count: number;
  draft_count: number;
}

export interface Activation {
  id: number;
  version_id: number;
  version_number: number | null;
  previous_version_number: number | null;
  action: "activate" | "rollback";
  created_at: string;
}

export interface PlaygroundResult {
  status: DocumentStatus;
  filename: string;
  media_type: string | null;
  prompt: { version_id: number; label: string; version_number: number; status: string };
  data: ExtractedData | null;
  raw_response: Record<string, unknown> | null;
  issues: ValidationIssue[];
  metadata: DocumentMetadata;
  events: ProcessingEvent[];
  error_code: string | null;
  error_message: string | null;
  production_duplicate: { document_id: string; reason: string } | null;
  isolation_notice: string;
}

export interface Counts {
  correct: number;
  incorrect: number;
  missing: number;
  unexpected: number;
  scored: number;
  accuracy: number | null;
  missing_rate: number | null;
  unexpected_rate: number | null;
}

export interface RunMetrics {
  cases: number;
  overall: Counts;
  document_fields: Counts;
  line_fields: Counts;
  monetary: Counts;
  classification_accuracy: number | null;
  supplier_accuracy: number | null;
  document_number_accuracy: number | null;
  date_accuracy: number | null;
  line_recall: number | null;
  line_precision: number | null;
  line_f1: number | null;
  expected_lines: number;
  extracted_lines: number;
  matched_lines: number;
}

export interface CaseMetrics {
  document_fields: Counts;
  line_fields: Counts;
  monetary: Counts;
  overall: Counts;
  classification_correct: boolean;
  supplier_correct: boolean | null;
  document_number_correct: boolean | null;
  expected_lines: number;
  extracted_lines: number;
  matched_lines: number;
  line_recall: number | null;
  line_precision: number | null;
}

export type Outcome = "correct" | "incorrect" | "missing" | "unexpected";

export interface FieldOutcome {
  field: string;
  expected: string | null;
  actual: string | null;
  outcome: Outcome;
}

export interface LinePair {
  expected_index: number | null;
  actual_index: number | null;
  match: "product_code" | "product_name" | "fuzzy_name" | "unmatched" | "unexpected";
  product: string | null;
  fields: FieldOutcome[];
}

export interface RegressionCase {
  case_id: string;
  filename: string;
  pipeline_status: DocumentStatus;
  metrics: CaseMetrics | null;
  comparison: { document_fields: FieldOutcome[]; lines: LinePair[] } | null;
  issues: ValidationIssue[];
  error_message: string | null;
  duration_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
}

export interface Comparison {
  baseline_run_id: number;
  candidate_run_id: number;
  baseline_prompt_version_number?: number;
  same_dataset: boolean;
  metrics: { metric: string; baseline: number | null; candidate: number | null; delta: number | null }[];
  cases: { case_id: string; baseline: number | null; candidate: number | null; delta: number | null }[];
  regressions: string[];
  verdict: "worse" | "better" | "same";
}

export interface RegressionRun {
  id: number;
  prompt_version_id: number;
  prompt_version_number: number | null;
  prompt_status: string | null;
  dataset_key: string;
  status: "RUNNING" | "COMPLETED" | "FAILED";
  mode: string;
  provider: string;
  model: string;
  total_cases: number;
  completed_cases: number;
  metrics: RunMetrics | null;
  error_message: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface RegressionRunDetail extends RegressionRun {
  cases: RegressionCase[];
  baseline: Comparison | null;
}

export interface Dataset {
  key: string;
  name: string;
  description: string;
  cases: { case_id: string; filename: string | null; description: string; document_type: DocumentType | null }[];
}

export interface Summary {
  currency: string;
  total_spend: number;
  total_vat: number;
  average_invoice: number | null;
  spend_by_currency: Record<string, number>;
  invoices: number;
  invoices_without_total: number;
  delivery_notes: number;
  documents: number;
  suppliers: number;
  sites: number;
  needs_review: number;
  spend_basis: string;
}

export interface SupplierRow {
  key: string;
  supplier: string;
  total: number;
  invoices: number;
  delivery_notes: number;
}

export interface SiteRow {
  key: string;
  site: string;
  total: number;
  invoices: number;
  delivery_notes: number;
}

export interface MonthRow {
  month: string;
  spend: number;
  invoices: number;
  delivery_notes: number;
}

export interface ProductSeries {
  key: string;
  product_name: string;
  unit: string | null;
  currency: string | null;
  points: number;
  suppliers: string[];
}

export interface PricePoint {
  date: string | null;
  unit_price: number;
  quantity: number | null;
  supplier: string | null;
  site: string | null;
  document_id: string;
  document_number: string | null;
}

export interface PriceTrend {
  key: string;
  product_name?: string;
  unit?: string | null;
  currency?: string | null;
  points: PricePoint[];
  change_ratio: number | null;
}

export interface PriceTrends {
  products: ProductSeries[];
  trend: PriceTrend | null;
}

export interface DeliveryNotesAnalytics {
  count: number;
  by_site: { site: string; count: number }[];
  top_products: { product_name: string; unit: string | null; quantity: number }[];
}

export interface FilterOptions {
  suppliers: { key: string; label: string }[];
  sites: { key: string; label: string }[];
  date_min: string | null;
  date_max: string | null;
}
