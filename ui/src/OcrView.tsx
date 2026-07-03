import { useEffect, useRef, useState } from "react";
import { sourceUrl } from "./api";
import { loadPdf, renderPage } from "./pdf";
import type { ExtractedDoc, OutputRow } from "./types";

const SCALE = 1.15;

interface Props {
  doc: ExtractedDoc; // the scanned (image-only) document
  rows: OutputRow[]; // full-run rows; the ones cited from this scan are highlighted
  onClose: () => void;
}

type Status = "loading" | "ready" | "error";

interface Seg {
  text: string;
  mark: boolean;
}

// Split `text` so that every occurrence of any `snippet` is wrapped for highlight.
// The cited snippets are verbatim substrings of the OCR text, so exact indexOf is
// enough; overlaps are skipped.
function segment(text: string, snippets: string[]): Seg[] {
  const ranges: [number, number][] = [];
  for (const s of snippets) {
    if (!s) continue;
    let from = 0;
    for (;;) {
      const i = text.indexOf(s, from);
      if (i < 0) break;
      ranges.push([i, i + s.length]);
      from = i + s.length;
    }
  }
  if (ranges.length === 0) return [{ text, mark: false }];
  ranges.sort((a, b) => a[0] - b[0]);
  const segs: Seg[] = [];
  let cursor = 0;
  for (const [a, b] of ranges) {
    if (a < cursor) continue; // overlapping match already covered
    if (a > cursor) segs.push({ text: text.slice(cursor, a), mark: false });
    segs.push({ text: text.slice(a, b), mark: true });
    cursor = b;
  }
  if (cursor < text.length) segs.push({ text: text.slice(cursor), mark: false });
  return segs;
}

export function OcrView({ doc, rows, onClose }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [dims, setDims] = useState({ width: 0, height: 0 });
  const [page, setPage] = useState(1);
  const pages = doc.page_count ?? 1;

  // Render the selected page of the scan as an image (#UI-d: multi-page scans
  // are navigable). A scan has no text layer, so there is nothing to highlight
  // on the image itself — we prove the source is a picture here, and highlight
  // the citation in the OCR-text pane instead.
  useEffect(() => {
    let cancelled = false;
    setStatus("loading");
    loadPdf(sourceUrl(doc.source_url))
      .then(async (pdf) => {
        if (cancelled || !canvasRef.current) return;
        const r = await renderPage(pdf, page, canvasRef.current, "", SCALE);
        if (cancelled) return;
        setDims({ width: r.width, height: r.height });
        setStatus("ready");
      })
      .catch(() => !cancelled && setStatus("error"));
    return () => {
      cancelled = true;
    };
  }, [doc.source_url, page]);

  const cited = rows.filter((r) => r.source_url === doc.source_url);
  const cer = doc.ocr_cer;
  const segs = segment(doc.text, cited.map((c) => c.verbatim_snippet));

  return (
    <aside className="drawer ocr-drawer">
      <div className="drawer-head">
        <div>
          <strong>OCR</strong>
          <span className="drawer-title">{doc.title}</span>
        </div>
        <button className="ghost" onClick={onClose} aria-label="Close OCR view">
          ✕
        </button>
      </div>

      <div className="ocr-meta">
        <span className="pill scan">image-only scan</span>
        <span className="pill ocrd">OCR recovered</span>
        {cer != null && (
          <span className={`pill ${cer < 0.05 ? "ok" : "bad"}`}>
            CER {(cer * 100).toFixed(2)}% {cer < 0.05 ? "· clean" : "· needs review"}
          </span>
        )}
        {doc.page_count != null && <span className="pill">page {page} / {doc.page_count}</span>}
      </div>

      <p className="ocr-explain">
        A standard PDF reader finds <b>no selectable text</b> on this page — it is a scanned
        image. ARDEA routed it to OCR, recovered the text on the right, then mapped and{" "}
        <b>verbatim-verified</b> each provision against that recovered text.
      </p>

      <div className="ocr-split">
        <div className="ocr-pane">
          <div className="ocr-pane-cap">
            Scanned source · page {page} (rendered image)
            {pages > 1 && (
              <span className="ocr-page-nav">
                <button className="ghost-sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} aria-label="Previous page">
                  ‹
                </button>
                <button className="ghost-sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} aria-label="Next page">
                  ›
                </button>
              </span>
            )}
          </div>
          {status === "loading" && <p className="muted">Rendering page…</p>}
          {status === "error" && <p className="muted">Could not render the page image.</p>}
          <div className="ocr-canvas-wrap" style={{ width: dims.width || undefined }}>
            <canvas ref={canvasRef} />
          </div>
        </div>

        <div className="ocr-pane">
          <div className="ocr-pane-cap">
            Text recovered by OCR{cited.length > 0 ? " · citation highlighted" : ""}
          </div>
          <pre className="ocr-text">
            {segs.map((s, i) =>
              s.mark ? <mark key={i}>{s.text}</mark> : <span key={i}>{s.text}</span>,
            )}
          </pre>
          {cited.length > 0 && (
            <div className="ocr-cites">
              {cited.map((c, i) => (
                <div className="ocr-cite" key={i}>
                  <code className="ind">{c.indicator_id}</code>
                  <span className="art">{c.article_section}</span>
                  <span className={`tag ${c.discovery_tag}`}>{c.discovery_tag}</span>
                  {c.location_reference && <span className="loc">{c.location_reference}</span>}
                  <span className="verified-chip">✓ verbatim verified</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}
