import type { PipelineResult } from "./types";

export async function runPipeline(
  country: string,
  pillar: number,
  taxonomy?: string,
): Promise<PipelineResult> {
  const res = await fetch("/api/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ country, pillar, taxonomy }),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail.detail ?? `Request failed: ${res.status}`);
  }
  return res.json();
}
