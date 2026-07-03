// Mirrors ardea.domain.models.PipelineResult (mode="json").

export type DiscoveryTag = "NEW" | "KNOWN";
export type ReviewStatus = "auto_accept" | "review" | "conflict" | "rejected";
export type Coverage = "horizontal" | "sectoral" | "unknown";

export interface OutputRow {
  economy: string;
  law_name: string;
  law_number: string;
  last_amended: string;
  pillar: number;
  indicator_id: string;
  coverage: Coverage;
  sector: string;
  article_section: string;
  discovery_tag: DiscoveryTag;
  location_reference: string;
  verbatim_snippet: string;
  mapping_rationale: string;
  source_url: string;
  confidence: number | null;
  relevance: number | null; // in-RDTII-scope relevance, distinct from confidence
  rdtii_score: number | null; // optional Zone-3 indicator score (0 / 0.25 / 0.5 / 1)
  flag_for_review: boolean; // legal-ambiguity signal (#70): conflict / carve-out / OCR garble
  needs_verification: boolean; // below-auto-accept routing signal (#70), distinct from the flag
  source_urls: string[]; // every citing URL (Act + subsidiary Regulation, ...)
  law_names: string[];
  law_numbers: string[]; // multi-instrument statute numbers (#68); scalar law_number = first
  notes: string;
  // technical-judge metadata (issue #17) — present in the JSON, surfaced in the row detail
  ocr_quality_cer: number | null;
  source_pdf_path: string | null;
  raw_context: string;
  reasoning_trace: string;
  semantic_score: number | null; // Pass-1 cosine for the mapped indicator (#45)
  keyword_score: number | null; // Pass-1 keyword-overlap fraction
  served_by: string; // model that produced this mapping (primary or open-weights fallback)
}

// Optional Zone-3 score: per-indicator 0 / 0.25 / 0.5 / 1 + weighted pillar aggregate.
export interface IndicatorScore {
  code: string;
  rdtii_number: string;
  score: number;
  weight: number | null;
  coverage: Coverage;
  rationale: string;
  evidence_count: number;
}
export interface PillarScore {
  pillar: number;
  score: number;
  indicators: IndicatorScore[];
}

// Backend adapter wiring (GET /api/config) — drives the source-mode badge + recall.
export interface RunConfig {
  version: string;
  crawler: string; // fixture | playwright
  search: string; // seed | searxng
  llm_default: string;
  taxonomy: string;
  gold_available: boolean;
  mapping_system?: string; // the system prompt every mapping call uses
}

// Round 1 gold indicator codes (GET /api/gold) for the recall readout.
// `absence_codes`: gold codes whose substantive finding is a genuine absence
// (polarity-aware, mirrors eval/run.py) — a synthesized absence row covering
// one of these counts as coverage, exactly as `make eval` scores it.
export interface GoldResult {
  available: boolean;
  codes: string[];
  absence_codes?: string[];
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
  coverage: Coverage;
  sector: string;
  data_type: "personal" | "non_personal" | "unknown";
  relevance: number;
}

export interface VerifiedMapping {
  document_id: string;
  mapping: ProvisionMapping;
  status: ReviewStatus;
  verbatim_ok: boolean;
  classifier_agrees: boolean | null;
  discovery_tag: DiscoveryTag;
  notes: string;
  llm_prompt: string; // exact user prompt the model received (source text + candidates)
  llm_response: string; // raw structured response the model returned
}

export type DocType = "html" | "pdf_native" | "pdf_scanned";

export interface ExtractedDoc {
  title: string;
  source_url: string;
  binding: string;
  doc_type: DocType;
  ocr_cer: number | null; // character-error-rate estimate; non-null only when OCR'd
  page_count: number | null;
  served_via?: string | null; // fixture | http | browser | bundled_fallback (fetch provenance)
  text: string; // the extracted (for a scan: OCR-recovered) text
}

// One `mapping.verified` SSE payload — lets the Map stage show provisions live.
export interface LiveMapping {
  indicator: string;
  article: string;
  status: ReviewStatus;
  tag: DiscoveryTag;
  verbatim_ok: boolean;
  coverage: Coverage;
  data_type: "personal" | "non_personal" | "unknown";
  relevance: number;
  confidence: number;
  conflict_detected: boolean;
  classifier_agrees: boolean | null;
  excerpt: string;
  notes: string;
  semantic_score: number | null; // Pass-1 cosine for the mapped indicator (#45)
  keyword_score: number | null; // Pass-1 keyword-overlap fraction
  served_by: string; // model that produced this mapping (primary or fallback)
}

export interface DiscoverResult {
  sources: DiscoveredSource[];
  documents: ExtractedDoc[];
}

// One error-checking finding against the organisers' Round-1 baseline (#94):
// a law the inventory cites on a non-official host (mirror/blog/NGO), or with
// no URL at all, plus the official portal to use instead.
export interface BaselineDiscrepancy {
  economy: string;
  law: string;
  issue: string; // non_official_source | missing_source_url
  baseline_url: string;
  baseline_host: string;
  detail: string;
  suggested_official_source: string;
}

export interface PipelineResult {
  country: string;
  pillar: number;
  taxonomy_profile: string;
  rows: OutputRow[];
  sources: DiscoveredSource[];
  verified: VerifiedMapping[];
  pillar_score: PillarScore | null;
  baseline_discrepancies?: BaselineDiscrepancy[];
  cost: { model_version: string; usd: number; seconds: number; documents: number };
}

// /api/indicators — human-readable taxonomy entry (code -> what it measures).
export interface IndicatorInfo {
  code: string;
  name: string;
  definition: string;
  rdtii_number?: string | null;
}
