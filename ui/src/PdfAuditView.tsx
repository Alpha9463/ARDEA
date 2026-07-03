import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { sourceUrl } from "./api";
import { findSnippetPage, loadPdf, renderPage, type HighlightBox } from "./pdf";

const SCALE = 1.4;

interface Props {
  url: string;
  snippet: string;
  pageHint: number; // 0 when unknown
  title: string;
  onClose: () => void;
}

type Status = "loading" | "ready" | "error";

export function PdfAuditView({ url, snippet, pageHint, title, onClose }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(0);
  const [status, setStatus] = useState<Status>("loading");
  const [boxes, setBoxes] = useState<HighlightBox[]>([]);
  const [dims, setDims] = useState({ width: 0, height: 0 });

  // Load the document and jump to the page that holds the snippet.
  useEffect(() => {
    let cancelled = false;
    setStatus("loading");
    setPdf(null);
    // Load via the backend's manifest-gated same-origin proxy (like the OCR view):
    // works fully offline and avoids CORS on live gov hosts. Falls back to the raw
    // URL so a replayed run without a matching backend manifest still renders.
    loadPdf(sourceUrl(url))
      .catch(() => loadPdf(url))
      .then(async (doc) => {
        if (cancelled) return;
        const found = await findSnippetPage(doc, snippet, pageHint);
        if (cancelled) return;
        setPdf(doc);
        setPage(found || pageHint || 1);
        setStatus("ready");
      })
      .catch(() => !cancelled && setStatus("error"));
    return () => {
      cancelled = true;
    };
  }, [url, snippet, pageHint]);

  // Render the current page and compute highlight boxes.
  useEffect(() => {
    if (!pdf || !page || !canvasRef.current) return;
    let cancelled = false;
    renderPage(pdf, page, canvasRef.current, snippet, SCALE)
      .then((r) => {
        if (cancelled) return;
        setBoxes(r.highlights);
        setDims({ width: r.width, height: r.height });
      })
      .catch(() => !cancelled && setStatus("error"));
    return () => {
      cancelled = true;
    };
  }, [pdf, page, snippet]);

  const numPages = pdf?.numPages ?? 0;

  return (
    <aside className="drawer">
      <div className="drawer-head">
        <div>
          <strong>Audit</strong>
          <span className="drawer-title">{title}</span>
        </div>
        <button className="ghost" onClick={onClose} aria-label="Close audit view">
          ✕
        </button>
      </div>

      {snippet ? (
        <blockquote className="audit-snippet">“{snippet}”</blockquote>
      ) : (
        <blockquote className="audit-snippet muted">
          Absence row — no provision to quote; the cited general law is shown below.
        </blockquote>
      )}

      {status === "loading" && <p className="muted">Loading document…</p>}

      {status === "error" && (
        <div className="audit-fallback">
          <p>
            Couldn’t render this document inline; it’s likely served from another
            origin without CORS, or isn’t a PDF.
          </p>
          <a href={url} target="_blank" rel="noreferrer">
            Open the source document ↗
          </a>
          <p className="muted small">
            The verbatim snippet above is the exact, citation-verified text to look
            for{pageHint ? ` (page ${pageHint})` : ""}.
          </p>
        </div>
      )}

      {status === "ready" && (
        <>
          <div className="pager">
            <button className="ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              ‹ Prev
            </button>
            <span className="muted">
              Page {page} / {numPages}
            </span>
            <button
              className="ghost"
              disabled={page >= numPages}
              onClick={() => setPage((p) => p + 1)}
            >
              Next ›
            </button>
          </div>
          <div className="page-wrap" style={{ width: dims.width, height: dims.height }}>
            <canvas ref={canvasRef} />
            {boxes.map((b, i) => (
              <div
                key={i}
                className="hl"
                style={{ left: b.left, top: b.top, width: b.width, height: b.height }}
              />
            ))}
          </div>
        </>
      )}
    </aside>
  );
}
