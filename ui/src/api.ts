import type { DiscoverResult, GoldResult, PipelineResult, RunConfig, StreamEvent, IndicatorInfo } from "./types";

// Stream a full pipeline run over Server-Sent Events, calling `onEvent` for each
// source/document/mapping/result event as the crawl produces it. Resolves when
// the server sends `done`; rejects on a transport error.
export function streamRun(
  country: string,
  pillar: number,
  llm: string | undefined,
  crawler: string | undefined,
  onEvent: (ev: StreamEvent) => void,
  opts?: { noCache?: boolean; signal?: AbortSignal },
): Promise<void> {
  return new Promise((resolve, reject) => {
    const params = new URLSearchParams({ country, pillar: String(pillar) });
    if (llm) params.set("llm", llm);
    if (crawler) params.set("crawler", crawler);
    if (opts?.noCache) params.set("no_cache", "true");
    const es = new EventSource(`/api/run/stream?${params.toString()}`);
    let settled = false;
    const finish = (err?: Error) => {
      if (settled) return;
      settled = true;
      es.close();
      opts?.signal?.removeEventListener("abort", onAbort);
      err ? reject(err) : resolve();
    };
    // Superseded by a newer run: close the connection so the backend stops
    // streaming (matters in live mode) and reject with an AbortError the caller
    // recognises and swallows.
    const onAbort = () => finish(new DOMException("run superseded", "AbortError"));
    if (opts?.signal) {
      if (opts.signal.aborted) return finish(new DOMException("run superseded", "AbortError"));
      opts.signal.addEventListener("abort", onAbort);
    }
    es.onmessage = (e) => {
      try {
        onEvent(JSON.parse(e.data) as StreamEvent);
      } catch {
        // ignore malformed keep-alive / partial frames
      }
    };
    es.addEventListener("done", () => finish());
    // EventSource cannot read the HTTP status, so a 4xx (e.g. unrecognised economy)
    // and a dead backend look identical here — say so, instead of a bare
    // "stream connection failed" a judge can't act on.
    es.onerror = () =>
      finish(
        new Error(
          "The run could not start — check the economy name (e.g. SG or “Singapore”) and that the API server is running.",
        ),
      );
  });
}

// Render a discovered document's bytes through the backend's manifest-gated proxy
// (e.g. to display the scanned PDF in the OCR view). Returns a same-origin URL the
// browser/pdf.js can load, avoiding cross-origin fetches of the source host.
export function sourceUrl(url: string): string {
  return `/api/source?url=${encodeURIComponent(url)}`;
}

// Backend adapter wiring (offline fixtures vs live crawl, gold availability).
export async function getIndicators(): Promise<IndicatorInfo[]> {
  const res = await fetch("/api/indicators");
  if (!res.ok) throw new Error(`GET /api/indicators -> ${res.status}`);
  return res.json();
}

export async function getConfig(): Promise<RunConfig> {
  const res = await fetch("/api/config");
  if (!res.ok) throw new Error(`config failed: ${res.status}`);
  return res.json();
}

// Round 1 gold indicator codes for the recall readout.
export async function getGold(country: string, pillar: number): Promise<GoldResult> {
  const res = await fetch(`/api/gold?country=${encodeURIComponent(country)}&pillar=${pillar}`);
  if (!res.ok) return { available: false, codes: [] };
  return res.json();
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

// Non-streaming run (POST /api/run). Used for raw-provision "paste a clause" mode,
// which skips discovery and maps the pasted text directly, so there is no SSE phase.
export async function runPipeline(
  country: string,
  pillar: number,
  opts?: { llm?: string; crawler?: string; provisionText?: string; noCache?: boolean },
): Promise<PipelineResult> {
  const body: Record<string, unknown> = { country, pillar };
  if (opts?.llm) body.llm = opts.llm;
  if (opts?.crawler) body.crawler = opts.crawler;
  if (opts?.provisionText) body.provision_text = opts.provisionText;
  if (opts?.noCache) body.no_cache = true;
  const res = await fetch("/api/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail.detail ?? `Request failed: ${res.status}`);
  }
  return res.json();
}
