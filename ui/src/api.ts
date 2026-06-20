import type { DiscoverResult, PipelineResult } from "./types";

// Render a discovered document's bytes through the backend's manifest-gated proxy
// (e.g. to display the scanned PDF in the OCR view). Returns a same-origin URL the
// browser/pdf.js can load, avoiding cross-origin fetches of the source host.
export function sourceUrl(url: string): string {
  return `/api/source?url=${encodeURIComponent(url)}`;
}

// Fast phase: discover + extract only (no LLM), so the UI can show sources and
// documents immediately while the slow mapping runs separately.
export async function discoverPhase(country: string, pillar: number): Promise<DiscoverResult> {
  const res = await fetch("/api/discover", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ country, pillar }),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail.detail ?? `Request failed: ${res.status}`);
  }
  return res.json();
}

export async function runPipeline(
  country: string,
  pillar: number,
  llm?: string,
): Promise<PipelineResult> {
  const res = await fetch("/api/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ country, pillar, llm }),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail.detail ?? `Request failed: ${res.status}`);
  }
  return res.json();
}
