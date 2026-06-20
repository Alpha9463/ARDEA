// Mirrors ardea.domain.models.PipelineResult (mode="json").

export type DiscoveryTag = "NEW" | "KNOWN";
export type ReviewStatus = "auto_accept" | "review" | "conflict" | "rejected";

export interface OutputRow {
  economy: string;
  law_name: string;
  law_number: string;
  last_amended: string;
  indicator_id: string;
  article_section: string;
  discovery_tag: DiscoveryTag;
  location_reference: string;
  verbatim_snippet: string;
  mapping_rationale: string;
  source_url: string;
  confidence: number | null;
  notes: string;
  // technical-judge metadata (issue #17) — present in the JSON, surfaced in the row detail
  ocr_quality_cer: number | null;
  source_pdf_path: string | null;
  raw_context: string;
  reasoning_trace: string;
}

// Backend adapter wiring (GET /api/config) — drives the source-mode badge + recall.
export interface RunConfig {
  version: string;
  crawler: string; // fixture | playwright
  search: string; // seed | searxng
  llm_default: string;
  taxonomy: string;
  gold_available: boolean;
}

// Round 1 gold indicator codes (GET /api/gold) for the recall readout.
export interface GoldResult {
  available: boolean;
  codes: string[];
}

// Live run events streamed by GET /api/run/stream (Server-Sent Events). `type`
// discriminates; source/document events mirror the model shapes above.
export interface StreamEvent {
  type: string;
  [key: string]: unknown;
}

export interface DiscoveredSource {
  url: string;
  domain: string;
  authority_status: string; // "authoritative" | "quarantined"
  binding: string; // "binding" | "guidance" | "unknown"
  kind: string;
  discovered_via: string; // "seed" | "searxng" | "crawl" | "reference_chase"
  quarantine_reason: string | null;
}

export interface SourceSpan {
  article_ref: string;
  char_start: number;
  char_end: number;
  verbatim_excerpt: string;
  page: number | null;
}

export interface ProvisionMapping {
  indicator_code: string;
  source_span: SourceSpan;
  mapping_rationale: string;
  confidence: number;
  conflict_detected: boolean;
}

export interface VerifiedMapping {
  document_id: string;
  mapping: ProvisionMapping;
  status: ReviewStatus;
  verbatim_ok: boolean;
  classifier_agrees: boolean | null;
  discovery_tag: DiscoveryTag;
  notes: string;
}

export type DocType = "html" | "pdf_native" | "pdf_scanned";

export interface ExtractedDoc {
  title: string;
  source_url: string;
  binding: string;
  doc_type: DocType;
  ocr_cer: number | null; // character-error-rate estimate; non-null only when OCR'd
  page_count: number | null;
  text: string; // the extracted (for a scan: OCR-recovered) text
}

export interface DiscoverResult {
  sources: DiscoveredSource[];
  documents: ExtractedDoc[];
}

export interface PipelineResult {
  country: string;
  pillar: number;
  taxonomy_profile: string;
  rows: OutputRow[];
  sources: DiscoveredSource[];
  verified: VerifiedMapping[];
  cost: { model_version: string; usd: number; seconds: number; documents: number };
}
