// PDF.js plumbing for the audit view: load a source PDF, find the page that
// contains a verbatim snippet, and render that page with the snippet highlighted
// over the text layer. Kept framework-free so the React component stays thin.

import * as pdfjs from "pdfjs-dist";
import type { PDFDocumentProxy, PDFPageProxy } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

// A positioned text fragment in canvas (CSS-pixel) coordinates.
export interface HighlightBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface RenderedPage {
  width: number;
  height: number;
  highlights: HighlightBox[];
}

interface PdfTextItem {
  str: string;
  transform: number[];
  width: number;
  height: number;
}

const norm = (s: string): string => s.toLowerCase().replace(/\s+/g, " ").trim();

// getTextContent() yields TextItem | TextMarkedContent; keep only the former
// (those carry `str`). Cast through unknown — TextItem isn't structurally a
// subtype of our trimmed PdfTextItem, so a type-guard `filter` won't narrow.
function textItems(items: unknown[]): PdfTextItem[] {
  return items.filter((i) => typeof (i as { str?: unknown }).str === "string") as PdfTextItem[];
}

export async function loadPdf(url: string): Promise<PDFDocumentProxy> {
  return pdfjs.getDocument({ url, withCredentials: false }).promise;
}

async function pageText(page: PDFPageProxy): Promise<string> {
  const content = await page.getTextContent();
  return norm(textItems(content.items).map((i) => i.str).join(" "));
}

/** First 1-based page whose text contains `snippet`, preferring `hint`. 0 if none. */
export async function findSnippetPage(
  pdf: PDFDocumentProxy,
  snippet: string,
  hint = 0,
): Promise<number> {
  const q = norm(snippet);
  if (!q) return hint || 1;
  const order = [hint, ...Array.from({ length: pdf.numPages }, (_, i) => i + 1)].filter(
    (n) => n >= 1 && n <= pdf.numPages,
  );
  for (const n of order) {
    if ((await pageText(await pdf.getPage(n))).includes(q)) return n;
  }
  return 0;
}

// 2-D affine compose, pdf.js [a,b,c,d,e,f] convention (apply m2 then m1).
function compose(m1: number[], m2: number[]): number[] {
  return [
    m1[0] * m2[0] + m1[2] * m2[1],
    m1[1] * m2[0] + m1[3] * m2[1],
    m1[0] * m2[2] + m1[2] * m2[3],
    m1[1] * m2[2] + m1[3] * m2[3],
    m1[0] * m2[4] + m1[2] * m2[5] + m1[4],
    m1[1] * m2[4] + m1[3] * m2[5] + m1[5],
  ];
}

/** The consecutive run of text items whose concatenation contains `snippet`. */
function matchingItems(items: PdfTextItem[], snippet: string): PdfTextItem[] {
  const q = norm(snippet);
  if (!q) return [];
  for (let i = 0; i < items.length; i++) {
    let acc = "";
    for (let j = i; j < items.length && j < i + 250; j++) {
      acc = norm(`${acc} ${items[j].str}`);
      if (acc.includes(q)) return items.slice(i, j + 1);
      if (acc.length > q.length + 60) break; // overshot without a match
    }
  }
  return [];
}

/** Render `pageNum` into `canvas` at `scale`, returning snippet highlight boxes. */
export async function renderPage(
  pdf: PDFDocumentProxy,
  pageNum: number,
  canvas: HTMLCanvasElement,
  snippet: string,
  scale: number,
): Promise<RenderedPage> {
  const page = await pdf.getPage(pageNum);
  const viewport = page.getViewport({ scale });
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("2D canvas context unavailable");

  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(viewport.width * dpr);
  canvas.height = Math.floor(viewport.height * dpr);
  canvas.style.width = `${viewport.width}px`;
  canvas.style.height = `${viewport.height}px`;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  await page.render({ canvasContext: ctx, viewport }).promise;

  const highlights: HighlightBox[] = [];
  try {
    const content = await page.getTextContent();
    for (const item of matchingItems(textItems(content.items), snippet)) {
      const t = compose(viewport.transform, item.transform);
      const height = Math.hypot(t[2], t[3]) || item.height * scale;
      highlights.push({
        left: t[4],
        top: t[5] - height,
        width: item.width * scale,
        height,
      });
    }
  } catch {
    // Highlighting is best-effort; the rendered page is still useful without it.
  }
  return { width: viewport.width, height: viewport.height, highlights };
}
