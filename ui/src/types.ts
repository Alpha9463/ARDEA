// Mirrors ardea.domain.models.PipelineResult (mode="json").

export type DiscoveryTag = "NEW" | "KNOWN";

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
}

export interface DiscoveredSource {
  url: string;
  domain: string;
  authority_status: string;
  binding: string;
  kind: string;
}

export interface PipelineResult {
  country: string;
  pillar: number;
  taxonomy_profile: string;
  rows: OutputRow[];
  sources: DiscoveredSource[];
  cost: { model_version: string; usd: number; seconds: number; documents: number };
}
