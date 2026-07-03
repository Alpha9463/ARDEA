import { useEffect, useRef, useState } from "react";
import { sourceUrl } from "./api";

interface Props {
  url: string; // the source document URL (used via the manifest-gated proxy)
  snippet: string; // verbatim clause to highlight
  locationReference: string; // e.g. "/Act/PDPA2012#pr26" — the anchor is parsed out
  title: string;
  onClose: () => void;
}

type Status = "loading" | "ready" | "error";

const escapeRe = (s: string): string => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

// The fragment after "#" in the location reference, e.g. "/Act/PDPA2012#pr26" -> "pr26".
function anchorOf(locationReference: string): string {
  const i = locationReference.indexOf("#");
  return i >= 0 ? locationReference.slice(i + 1) : "";
}

// Inject readable styling, focus the cited section by id, and highlight the
// verbatim clause inside it. Runs from the parent on a same-origin iframe doc.
function decorate(doc: Document, anchor: string, snippet: string): boolean {
  const style = doc.createElement("style");
  style.textContent = `
    html,body{background:#fff;}
    body{font:15px/1.65 -apple-system,system-ui,Segoe UI,sans-serif;color:#1a1d27;
      padding:1.4rem 1.8rem;max-width:860px;margin:0 auto;}
    h1{font-size:1.4rem;} h2{font-size:1.05rem;color:#444;}
    .ardea-focus{outline:2px solid rgba(91,140,255,.55);outline-offset:6px;border-radius:4px;}
    .ardea-hl{background:#fff19a;box-shadow:0 0 0 2px #ffe14d;border-radius:2px;}
  `;
  (doc.head ?? doc.documentElement).appendChild(style);

  const target = anchor ? doc.getElementById(anchor) : null;
  if (target) target.classList.add("ardea-focus");

  let highlighted = false;
  const words = snippet.trim().split(/\s+/).filter(Boolean).map(escapeRe);
  if (words.length) {
    const re = new RegExp(words.join("\\s+"), "i");
    const root = target ?? doc.body;
    const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node = walker.nextNode() as Text | null;
    while (node) {
      const m = re.exec(node.nodeValue ?? "");
      if (m) {
        const range = doc.createRange();
        range.setStart(node, m.index);
        range.setEnd(node, m.index + m[0].length);
        const mark = doc.createElement("mark");
        mark.className = "ardea-hl";
        try {
          range.surroundContents(mark);
          highlighted = true;
        } catch {
          // snippet spans element boundaries — the section focus is still useful
        }
        break;
      }
      node = walker.nextNode() as Text | null;
    }
  }
  (target ?? doc.body)?.scrollIntoView({ block: "center" });
  return highlighted || target !== null;
}

export function HtmlAuditView({ url, snippet, locationReference, title, onClose }: Props) {
  const frameRef = useRef<HTMLIFrameElement>(null);
  const [status, setStatus] = useState<Status>("loading");
  const anchor = anchorOf(locationReference);

  function onLoad() {
    const doc = frameRef.current?.contentDocument;
    if (!doc) {
      setStatus("error"); // cross-origin (e.g. live mode without the proxy)
      return;
    }
    try {
      decorate(doc, anchor, snippet);
      setStatus("ready");
    } catch {
      setStatus("error");
    }
  }

  // Reset to loading whenever the audited row changes.
  useEffect(() => setStatus("loading"), [url, locationReference]);

  return (
    <aside className="drawer html-drawer">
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
      {locationReference && (
        <div className="loc-ref">
          location reference <code>{locationReference}</code>
          {anchor && (
            <span className="muted small"> · jumped to the cited clause and highlighted it</span>
          )}
        </div>
      )}

      {status === "loading" && <p className="muted">Loading source page…</p>}
      {status === "error" && (
        <div className="audit-fallback">
          <p>Couldn’t render this page inline. The verbatim clause above is the exact text to find.</p>
          <a href={sourceUrl(url)} target="_blank" rel="noreferrer">
            Open the source document ↗
          </a>
        </div>
      )}

      <iframe
        ref={frameRef}
        className="html-frame"
        title={title}
        sandbox="allow-same-origin"
        src={`${sourceUrl(url)}${anchor ? `#${anchor}` : ""}`}
        onLoad={onLoad}
        style={{ display: status === "error" ? "none" : "block" }}
      />
    </aside>
  );
}
