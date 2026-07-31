import {
  Fragment,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import { getConfig, getGold, getIndicators, runPipeline, streamRun } from "./api";
import { HtmlAuditView } from "./HtmlAuditView";
import { OcrView } from "./OcrView";
import { PdfAuditView } from "./PdfAuditView";
import type {
  DiscoverResult,
  DiscoveredSource,
  ExtractedDoc,
  GoldResult,
  LiveMapping,
  OutputRow,
  PipelineResult,
  RunConfig,
  StreamEvent,
  VerifiedMapping,
} from "./types";

// A source the crawl fetched/judged but did NOT map (quarantined or fetch/extract failed).
interface SkippedSource {
  url: string;
  reason: string;
}

// Per-URL fetch provenance from the discovery.fetch event (good-citizen + cache story).
interface FetchInfo {
  served_via?: string | null;
  robots_allowed?: boolean | null;
  crawl_delay_s?: number | null;
  throttle_wait_s?: number | null;
}

// Round-1 sample economies + the final-round targets, incl. Timor-Leste (the
// 20-pt bonus economy — constitutional guarantee + honest absence rows). The
// free-text box still accepts any normalizable economy; these are the shortlist.
const COUNTRIES = ["SG", "AU", "MY", "TH", "IN", "ID", "CN", "LA", "MN", "RU", "TL"];
const STAGES = ["Discover", "Extract", "Map", "Verify", "Export"] as const;

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

type Theme = "light" | "dark";

// Theme is applied to <html data-theme> before paint by an inline script in
// index.html (stored choice → else OS preference). This hook mirrors that into
// React, follows live OS changes until the user picks explicitly, and persists.
function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() =>
    document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark",
  );
  const userChose = useRef(false);
  useEffect(() => {
    try {
      userChose.current = Boolean(localStorage.getItem("ardea-theme"));
    } catch {
      /* storage unavailable — fall back to following the OS */
    }
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = (e: MediaQueryListEvent) => {
      if (userChose.current) return;
      const next: Theme = e.matches ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      setTheme(next);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  const toggle = () =>
    setTheme((prev) => {
      const next: Theme = prev === "dark" ? "light" : "dark";
      userChose.current = true;
      document.documentElement.setAttribute("data-theme", next);
      try {
        localStorage.setItem("ardea-theme", next);
      } catch {
        /* ignore */
      }
      return next;
    });
  return [theme, toggle];
}

// ----------------------------------------------------------- animated logo ---
// The heron mark IS the system's live status. A derived `phase` (mapped from the
// existing run state) drives CSS animation states; a per-run `seed` injects bounded
// CSS custom properties so every run has a unique-but-tasteful generative signature.
type Phase = "idle" | "discover" | "extract" | "map" | "verify" | "done";

// Map the pipeline state we already track to a heron behaviour. No new source of truth.
function derivePhase(stage: number, thinking: boolean, hasResult: boolean): Phase {
  if (stage < 0) return hasResult ? "done" : "idle";
  if (stage >= 4) return "done";
  if (stage >= 3) return "verify";
  if (stage === 2 || thinking) return "map";
  if (stage === 1) return "extract";
  return "discover";
}

// Stable 32-bit string hash (FNV-1a-ish) so the per-run seed is reproducible from inputs.
function hashStr(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

// mulberry32 — a tiny deterministic PRNG. Same seed → same sequence, so a run's
// animation signature is stable across re-renders but unique per run.
function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Bounded, tasteful generative parameters for one run (hue stays in-brand; motion subtle).
function seedVars(seed: number): CSSProperties {
  const rnd = mulberry32(seed);
  const hue = Math.round((rnd() * 2 - 1) * 16); // -16°..16° within the brand palette
  const f = (lo: number, hi: number) => (lo + rnd() * (hi - lo)).toFixed(2);
  return {
    "--seed-hue": `${hue}deg`,
    "--r1-delay": `${f(0, 0.5)}s`,
    "--r2-delay": `${f(0.5, 1)}s`,
    "--r3-delay": `${f(1, 1.5)}s`,
    "--sweep-dur": `${f(1.5, 2.4)}s`,
    "--dip-dur": `${f(1, 1.5)}s`,
    "--g1-delay": `${f(0, 0.7)}s`,
    "--g2-delay": `${f(0.3, 1)}s`,
    "--g3-delay": `${f(0.6, 1.3)}s`,
  } as CSSProperties;
}

// A heron/egret (the genus *Ardea*) standing in profile: dagger beak, crown plume,
// S-neck, plump body with a tapering tail, and legs — with head-sense rings, map-glints
// and a verify check that the CSS animates per phase.
function Logo({ phase, seed, size = 34 }: { phase: Phase; seed: number; size?: number }) {
  return (
    <span className="logo" data-phase={phase} style={seedVars(seed)} aria-hidden="true">
      {/* viewBox tightly framed to the bird so it fills + centres the badge */}
      <svg className="heron" viewBox="4.6 7.9 22.8 22.8" width={size} height={size} fill="none">
        {/* sense rings — the scan (discover) */}
        <g className="ripples" stroke="currentColor" strokeWidth="1" fill="none">
          <ellipse className="ripple r1" cx="16" cy="19" rx="7" ry="7" />
          <ellipse className="ripple r2" cx="16" cy="19" rx="7" ry="7" />
          <ellipse className="ripple r3" cx="16" cy="19" rx="7" ry="7" />
        </g>
        {/* legs */}
        <g className="legs" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round">
          <path d="M16.8 23 L16.2 30.5" />
          <path d="M18.6 23 L19.1 30.5" />
        </g>
        {/* tail */}
        <path className="heron-tail" d="M20.5 19 L25.8 16.6 L21.4 20.8 Z" fill="currentColor" />
        {/* body */}
        <ellipse className="heron-body" cx="17.6" cy="20.2" rx="5.1" ry="3.7" fill="currentColor" />
        <path
          className="heron-wing"
          d="M14.8 19.4 C17 18.4 20 18.5 22.2 19.6"
          stroke="rgba(0,0,0,0.2)"
          strokeWidth="1"
          strokeLinecap="round"
        />
        {/* neck */}
        <path
          className="heron-neck"
          d="M19 13.8 C18 15.6 19.9 16.4 18.6 17.8"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        {/* head group — pivots for the sweep / dip */}
        <g className="heron-head-grp">
          <path
            className="heron-plume"
            d="M20.8 10 C23.6 9.7 25.6 11 26.1 13.3"
            stroke="currentColor"
            strokeWidth="1.2"
            strokeLinecap="round"
          />
          <path className="heron-beak" d="M16.9 11.4 L5.6 12.7 L16.9 12.6 Z" fill="currentColor" />
          <path
            className="heron-head"
            d="M16.7 11.5 C16.7 9.7 18.6 8.9 20.1 9.6 C21.5 10.3 21.4 12.7 19.8 13.4 C18.1 14 16.7 13.2 16.7 11.5 Z"
            fill="currentColor"
          />
          <circle className="heron-eye" cx="18.5" cy="11.1" r="0.85" fill="rgba(0,0,0,0.5)" />
        </g>
        {/* map glints near the beak — the catch */}
        <g className="glints" stroke="currentColor" strokeWidth="1" strokeLinecap="round">
          <path className="glint g1" d="M7 13 v2.2 M5.9 14.1 h2.2" />
          <path className="glint g2" d="M9.5 10.4 v1.7 M8.65 11.25 h1.7" />
          <path className="glint g3" d="M5 16 v1.5 M4.25 16.75 h1.5" />
        </g>
      </svg>
    </span>
  );
}

function ThemeIcon({ theme }: { theme: Theme }) {
  return theme === "dark" ? (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M20 14.4A8 8 0 0 1 9.6 4 8 8 0 1 0 20 14.4z" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
    </svg>
  ) : (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="4" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.1 5.1l1.4 1.4M17.5 17.5l1.4 1.4M18.9 5.1l-1.4 1.4M6.5 17.5l-1.4 1.4"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

function pageOf(loc: string): number {
  const m = /page\s+(\d+)/i.exec(loc);
  return m ? Number(m[1]) : 0;
}

const VIA: Record<string, string> = {
  seed: "seed",
  searxng: "search",
  crawl: "portal-crawl",
  reference_chase: "reference-chase",
};
const STATUS_LABEL: Record<string, string> = {
  auto_accept: "auto-accept",
  review: "review",
  conflict: "conflict",
  rejected: "rejected",
};
const DOC_TYPE_LABEL: Record<string, string> = {
  html: "HTML",
  pdf_native: "PDF",
  pdf_scanned: "scanned PDF",
};
const SERVED_LABEL: Record<string, string> = {
  fixture: "offline fixture",
  http: "live · HTTP",
  browser: "live · browser",
  bundled_fallback: "bundled scan (live fetch failed)",
  cache: "served from cache",
};

// A government source URL, rendered as a new-tab link to the law online.
function SourceLink({ url, children }: { url: string; children?: ReactNode }) {
  return (
    <a className="src-link" href={url} target="_blank" rel="noopener noreferrer" title={url}>
      {children ?? url} ↗
    </a>
  );
}

// The official 13-column policy-judge submission — mirrors
// ardea.domain.models.OFFICIAL_COLUMNS / OutputRow.as_official_row, written by the
// backend to <country>_P<pillar>.csv. The UI download MUST match this filename+schema.
const OFFICIAL_COLS = [
  "Economy", "Law Name", "Law Number / Ref", "Last Amended", "Indicator ID",
  "Article / Section", "Discovery Tag", "Location Reference", "Verbatim Snippet",
  "Mapping Rationale", "Source URL", "Confidence", "Notes",
];

// ARDEA's richer extended view for the technical judge — mirrors
// ardea.domain.models.OUTPUT_COLUMNS / OutputRow.as_ordered (adds Pillar / Coverage /
// Sector / Relevance / RDTII Score / Flag / Needs Verification), written to
// <country>_P<pillar>_extended.csv.
const EXTENDED_COLS = [
  "Economy", "Law Name", "Law Number / Ref", "Last Amended", "Pillar", "Indicator ID",
  "Coverage", "Sector", "Article / Section", "Discovery Tag", "Location Reference",
  "Verbatim Snippet", "Mapping Rationale", "Source URL", "Confidence", "Relevance",
  "RDTII Score", "Flag for Review", "Needs Verification", "Notes",
];

const num2 = (v: number | null) => (v == null ? "" : v.toFixed(2));
const laws = (o: OutputRow) => (o.law_names?.length ? o.law_names : [o.law_name]).join(" ; ");
const lawNums = (o: OutputRow) =>
  (o.law_numbers?.length ? o.law_numbers : [o.law_number]).filter(Boolean).join(" ; ");
const urlList = (o: OutputRow) => (o.source_urls?.length ? o.source_urls : [o.source_url]).filter(Boolean);
const urls = (o: OutputRow) => urlList(o).join("\n");

// Official UN economy names — the official submission cell must carry these (not the
// ISO code); mirrors ardea.domain.countries.official_name.
const UN_NAMES: Record<string, string> = {
  SG: "Singapore", AU: "Australia", MY: "Malaysia", TH: "Thailand", CN: "China",
  IN: "India", ID: "Indonesia", RU: "Russian Federation",
  LA: "Lao People's Democratic Republic", MN: "Mongolia", TL: "Timor-Leste",
};
const officialName = (code: string) => UN_NAMES[(code || "").toUpperCase()] ?? code;

// Compact display names for the quick-pick chips — the two long-form UN names
// would wrap the chip row; everywhere data-bearing keeps the official name.
const CHIP_NAMES: Record<string, string> = { LA: "Laos", RU: "Russia" };

// Synthesized absence / no-commitment rows carry this marker (ardea.domain.absence
// .ABSENCE_SERVED_BY); they have no provision to quote, so they stay OUT of the
// official "one row per provision" CSV (kept in the extended view + JSON).
const ABSENCE_SERVED_BY = "absence-synthesis";

function serialiseCsv(header: string[], rows: string[][]): string {
  const esc = (v: string) => `"${String(v).replace(/"/g, '""')}"`;
  // Prepend a UTF-8 BOM so Excel-on-Windows decodes non-Latin verbatim snippets
  // (Thai/Chinese/Russian) correctly instead of showing mojibake on double-click.
  return "﻿" + [header, ...rows].map((row) => row.map(esc).join(",")).join("\n");
}

// Mirrors _official_year in domain/models.py: the official Last-Amended cell
// carries the year only (template: "Year of most recent amendment").
function officialYear(lastAmended: string): string {
  const m = lastAmended.match(/\b(1[89]\d{2}|2\d{3})\b/);
  return m ? m[1] : lastAmended;
}

// 13-col official submission (matches OutputRow.as_official_row exactly): UN-name
// Economy, single Source URL (extras -> Notes), absence rows filtered out.
function toOfficialCsv(r: PipelineResult): string {
  const rows = r.rows
    .filter((o) => o.served_by !== ABSENCE_SERVED_BY)
    .map((o) => {
      const us = urlList(o);
      const extra = us.slice(1);
      const notes = extra.length
        ? [o.notes, "additional sources: " + extra.join(" ; ")].filter(Boolean).join("; ")
        : o.notes;
      return [
        officialName(o.economy), laws(o), lawNums(o), officialYear(o.last_amended), o.indicator_id,
        o.article_section, o.discovery_tag, o.location_reference, o.verbatim_snippet,
        o.mapping_rationale, us[0] ?? "", num2(o.confidence), notes,
      ];
    });
  return serialiseCsv(OFFICIAL_COLS, rows);
}

// 20-col extended view (matches OutputRow.as_ordered exactly) — keeps ALL rows.
function toExtendedCsv(r: PipelineResult): string {
  const rows = r.rows.map((o) => [
    o.economy, laws(o), lawNums(o), o.last_amended, o.pillar ? String(o.pillar) : "",
    o.indicator_id, o.coverage, o.sector, o.article_section, o.discovery_tag,
    o.location_reference, o.verbatim_snippet, o.mapping_rationale, urls(o),
    num2(o.confidence), num2(o.relevance), num2(o.rdtii_score),
    o.flag_for_review ? "Yes" : "No", o.needs_verification ? "Yes" : "No", o.notes,
  ]);
  return serialiseCsv(EXTENDED_COLS, rows);
}

function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

// A dashboard KPI tile.
function Kpi({ value, label, sub, accent }: { value: ReactNode; label: string; sub?: string; accent?: string }) {
  return (
    <div className="kpi">
      <b className={accent ? `accent-${accent}` : ""}>{value}</b>
      <span className="kpi-label">{label}</span>
      {sub && <span className="kpi-sub">{sub}</span>}
    </div>
  );
}

function SourceCard({ s, info }: { s: DiscoveredSource; info?: FetchInfo }) {
  const quarantined = s.authority_status === "quarantined";
  return (
    <div className={`src ${quarantined ? "bad" : ""}`}>
      <div className="src-top">
        <a className="dom" href={s.url} target="_blank" rel="noopener noreferrer" title={s.url}>
          {s.domain} ↗
        </a>
        <span className={`via via-${s.discovered_via}`}>{VIA[s.discovered_via] ?? s.discovered_via}</span>
      </div>
      <div className="src-tags">
        <span className={quarantined ? "pill bad" : "pill ok"}>
          {quarantined ? "Quarantined" : "Authoritative"}
        </span>
        {!quarantined && <span className={`pill ${s.binding === "binding" ? "bind" : "guide"}`}>{s.binding}</span>}
        {s.kind && s.kind !== "unknown" && <span className="pill kind">{s.kind.replace(/_/g, " ")}</span>}
      </div>
      {quarantined && s.quarantine_reason && (
        <div className="src-reason" title="why the authority gate blocked this host">
          {s.quarantine_reason}
        </div>
      )}
      {info && (
        <div className="src-fetch">
          {info.served_via && (
            <span className={`chip ${info.served_via === "cache" || info.served_via === "bundled_fallback" ? "ok" : ""}`}>
              {SERVED_LABEL[info.served_via] ?? info.served_via}
            </span>
          )}
          {info.robots_allowed && <span className="chip ok" title="robots.txt permitted this fetch">robots ✓</span>}
          {info.crawl_delay_s != null && info.crawl_delay_s > 0 && (
            <span className="chip" title="per-host politeness delay">
              {info.crawl_delay_s.toFixed(1)}s delay
              {info.throttle_wait_s ? ` · waited ${info.throttle_wait_s.toFixed(1)}s` : ""}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

// `verified` = false during the Map stage (citation not yet checked), true at Verify.
function MappingCard({ v, verified, system }: { v: VerifiedMapping; verified: boolean; system?: string }) {
  const m = v.mapping;
  return (
    <div className={`map ${verified ? `status-${v.status}` : "mapping"}`}>
      <div className="map-head">
        <code className="ind">{m.indicator_code}</code>
        <span className="art">{m.source_span.article_ref}</span>
        <span className={`tag ${v.discovery_tag}`}>{v.discovery_tag}</span>
        <span className="spacer" />
        {verified ? (
          <span className={`pill st st-${v.status}`}>{STATUS_LABEL[v.status] ?? v.status}</span>
        ) : (
          <span className="pill st st-mapping">mapping…</span>
        )}
      </div>
      <blockquote className="excerpt">“{m.source_span.verbatim_excerpt}”</blockquote>
      {m.mapping_rationale && <div className="map-rationale">{m.mapping_rationale}</div>}
      <div className="chips">
        {m.coverage && m.coverage !== "unknown" && (
          <span className="chip cov">{m.coverage}{m.coverage === "sectoral" && m.sector ? `: ${m.sector}` : ""}</span>
        )}
        {m.data_type && m.data_type !== "unknown" && (
          <span className="chip">{m.data_type === "personal" ? "personal data" : "non-personal"}</span>
        )}
        {m.relevance != null && <span className="chip">relevance {m.relevance.toFixed(2)}</span>}
        {m.conflict_detected && <span className="chip warn">conflict flagged</span>}
        {v.classifier_agrees != null && (
          <span className={`chip ${v.classifier_agrees ? "ok" : "warn"}`}>
            NLI {v.classifier_agrees ? "agrees" : "disagrees"}
          </span>
        )}
        {verified && v.notes && /out_of_scope|government/i.test(v.notes) && (
          <span className="chip warn">out of scope: government-data carve-out</span>
        )}
      </div>
      <div className="conf">
        <div className="conf-bar">
          <div
            className={`conf-fill ${verified ? `st-${v.status}` : "st-mapping"}`}
            style={{ width: `${Math.round(m.confidence * 100)}%` }}
          />
        </div>
        <span className="conf-num">conf {m.confidence.toFixed(2)}</span>
        {verified && v.verbatim_ok && <span className="verified-chip">✓ verbatim verified in source</span>}
      </div>
      {(v.llm_prompt || v.llm_response) && (
        <details className="llm-io">
          <summary>▸ model input / output</summary>
          {system && (
            <>
              <div className="io-label">system prompt (the anti-hallucination charter)</div>
              <pre className="io-block">{system}</pre>
            </>
          )}
          {v.llm_prompt && (
            <>
              <div className="io-label">INPUT — what the model was asked (source text + candidate indicators)</div>
              <pre className="io-block">{v.llm_prompt}</pre>
            </>
          )}
          {v.llm_response && (
            <>
              <div className="io-label">OUTPUT — the model's raw structured response</div>
              <pre className="io-block out">{v.llm_response}</pre>
            </>
          )}
        </details>
      )}
    </div>
  );
}

// Lightweight card driven by the live mapping.verified stream, so the viewer
// watches each provision get mapped + classified in real time (not just a counter).
function LiveCard({ m }: { m: LiveMapping }) {
  return (
    <div className={`map mapping live status-${m.status}`}>
      <div className="map-head">
        <code className="ind">{m.indicator}</code>
        <span className="art">{m.article}</span>
        <span className={`tag ${m.tag}`}>{m.tag}</span>
        <span className="spacer" />
        <span className={`pill st st-${m.status}`}>{STATUS_LABEL[m.status] ?? m.status}</span>
      </div>
      {m.excerpt && <blockquote className="excerpt">“{m.excerpt}”</blockquote>}
      <div className="chips">
        {m.coverage && m.coverage !== "unknown" && <span className="chip cov">{m.coverage}</span>}
        {m.data_type && m.data_type !== "unknown" && (
          <span className="chip">{m.data_type === "personal" ? "personal data" : "non-personal"}</span>
        )}
        <span className="chip">relevance {m.relevance.toFixed(2)}</span>
        <span className="chip">conf {m.confidence.toFixed(2)}</span>
        {m.semantic_score != null && (
          <span
            className="chip rank"
            title="Pass-1 ranking — semantic cosine vs keyword overlap (semantics dominate)"
          >
            sem {m.semantic_score.toFixed(2)} · kw {(m.keyword_score ?? 0).toFixed(2)}
          </span>
        )}
        {m.conflict_detected && <span className="chip warn">conflict</span>}
        <span className={`chip ${m.verbatim_ok ? "ok" : "warn"}`}>
          {m.verbatim_ok ? "✓ verbatim" : "✗ not verbatim"}
        </span>
        {m.served_by && (
          <span className="chip" title="model that produced this mapping (primary or fallback)">
            via {m.served_by}
          </span>
        )}
        {/out_of_scope|government/i.test(m.notes) && (
          <span className="chip warn">out of scope: gov-data carve-out</span>
        )}
      </div>
    </div>
  );
}

const COV_LABEL: Record<string, string> = { horizontal: "horizontal", sectoral: "sectoral", unknown: "—" };

// Colour tier for a score chip. The RDTII scale is 0 / 0.25 / 0.5 / 1 (7.4 adds
// the 0.25 DPIA-only level), so bucket into the three CSS tiers rather than keying
// the class off the raw value — an exact 0.25 has no `.s025` rule and would render
// unstyled. Restrictive (high) = bad/red, partial = amber, open (0) = ok/green.
const scoreTier = (v: number): string => (v >= 0.75 ? "s10" : v >= 0.25 ? "s05" : "s00");

// The Zone-3 scoring breakdown that explains the headline RDTII pillar score:
// every indicator's 0 / 0.25 / 0.5 / 1 score, weight, coverage, evidence + rationale.
function ScoreBreakdown({ score }: { score: NonNullable<PipelineResult["pillar_score"]> }) {
  return (
    <details className="score-panel" open>
      <summary>
        RDTII Pillar {score.pillar} score <b>{score.score.toFixed(2)}</b> — weighted indicator breakdown
        <span className="hint"> (0 = open · 1 = restrictive)</span>
      </summary>
      <table className="score-table">
        <thead>
          <tr>
            <th>Indicator</th>
            <th>Score</th>
            <th>Weight</th>
            <th>Coverage</th>
            <th>Evidence</th>
            <th>Why</th>
          </tr>
        </thead>
        <tbody>
          {score.indicators.map((s) => (
            <tr key={s.code} className={s.evidence_count === 0 ? "no-ev" : ""}>
              <td>
                <code>{s.code}</code>
                {s.rdtii_number ? <span className="muted"> · {s.rdtii_number}</span> : null}
              </td>
              <td>
                <span className={`score-chip ${scoreTier(s.score)}`}>{s.score.toFixed(2)}</span>
              </td>
              <td>{s.weight != null ? s.weight.toFixed(2) : "—"}</td>
              <td>{COV_LABEL[s.coverage] ?? s.coverage}</td>
              <td>{s.evidence_count}</td>
              <td className="muted">{s.rationale}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="rd-field">
      <span className="rd-label">{label}</span>
      <span className="rd-val">{children}</span>
    </div>
  );
}

// OCR character-error-rate as a colour-coded quality gate: green (clean) below 2%,
// amber (fair) below the 5% review gate, red (review) at/above it — so a judge sees
// scan quality at a glance, and why a dirty scan was flagged for human review.
function CerBadge({ cer }: { cer: number }) {
  const tier = cer >= 0.05 ? "review" : cer >= 0.02 ? "fair" : "clean";
  const note =
    tier === "review"
      ? "above the 5% gate → flagged for human review"
      : tier === "fair"
        ? "below the 5% review gate"
        : "clean scan";
  return (
    <span
      className={`cer-badge ${tier}`}
      title={`OCR character error rate: ${note} (lower is better)`}
    >
      OCR CER {(cer * 100).toFixed(2)}%
    </span>
  );
}

// CostEstimate.model_version is "<model>+ocr:<engine>+tax:<profile>"; split it into
// readable provenance so the demo shows which model + OCR engine actually ran.
function modelProvenance(modelVersion: string): { model: string; detail: string } {
  const parts = modelVersion.split("+");
  const model = parts[0] || "stub";
  const ocr = parts.find((p) => p.startsWith("ocr:"))?.slice(4);
  const tax = parts.find((p) => p.startsWith("tax:"))?.slice(4);
  const detail = [`served via ${model}`, ocr && `OCR ${ocr}`, tax && `taxonomy ${tax}`]
    .filter(Boolean)
    .join(" · ");
  return { model, detail };
}

// Everything the backend knows about one provision — the full OutputRow, including
// the technical-judge metadata that the CSV can't hold.
function RowDetail({ r, onAudit }: { r: OutputRow; onAudit: () => void }) {
  return (
    <div className="row-detail">
      <div className="rd-grid">
        <Field label={(r.law_names?.length ?? 0) > 1 ? "Laws (consolidated)" : "Law"}>
          {(r.law_names?.length ? r.law_names : [r.law_name]).join(" ; ")}
          {r.law_number ? ` (${r.law_number})` : ""}
        </Field>
        {r.last_amended && <Field label="Last amended">{r.last_amended}</Field>}
        <Field label="Indicator">
          {r.indicator_id}
          {r.pillar ? ` · Pillar ${r.pillar}` : ""}
        </Field>
        <Field label="Coverage">
          {r.coverage}
          {r.coverage === "sectoral" && r.sector ? ` · ${r.sector}` : ""}
        </Field>
        <Field label="Article / Section">{r.article_section}</Field>
        <Field label="Discovery tag">{r.discovery_tag}</Field>
        {r.rdtii_score != null && <Field label="RDTII score">{r.rdtii_score.toFixed(2)}</Field>}
        <Field label="Flag for review">{r.flag_for_review ? "Yes — legal ambiguity" : "No"}</Field>
        <Field label="Needs verification">
          {r.needs_verification ? "Yes — below auto-accept confidence" : "No"}
        </Field>
        <Field label="Location reference">
          {r.location_reference ? (
            <button className="loc-link" onClick={onAudit} title="open the cited clause in source">
              {r.location_reference}
            </button>
          ) : (
            "—"
          )}
        </Field>
        <Field label="Confidence">{r.confidence?.toFixed(2) ?? "n/a"}</Field>
        <Field label="Relevance">{r.relevance?.toFixed(2) ?? "n/a"}</Field>
        {(r.semantic_score != null || r.keyword_score != null) && (
          <Field label="Pass-1 ranking">
            semantic {r.semantic_score?.toFixed(2) ?? "—"} · keyword{" "}
            {r.keyword_score?.toFixed(2) ?? "—"}
          </Field>
        )}
        {r.served_by && <Field label="Mapped by">{r.served_by}</Field>}
        <Field label={(r.source_urls?.length ?? 0) > 1 ? "Source URLs" : "Source URL"}>
          <span className="src-link-list">
            {(r.source_urls?.length ? r.source_urls : [r.source_url]).map((u) => (
              <SourceLink key={u} url={u} />
            ))}
          </span>
        </Field>
        {r.ocr_quality_cer != null && (
          <Field label="OCR quality">
            <CerBadge cer={r.ocr_quality_cer} />
            {r.source_pdf_path ? ` · ${r.source_pdf_path.split("/").pop()}` : ""}
          </Field>
        )}
        {r.mapping_rationale && <Field label="Rationale">{r.mapping_rationale}</Field>}
        {r.notes && <Field label="Status / notes">{r.notes}</Field>}
        {r.reasoning_trace && <Field label="Reasoning">{r.reasoning_trace}</Field>}
      </div>
      <div className="rd-badges">
        {r.flag_for_review && <span className="chip warn">flagged for review</span>}
        {/out_of_scope|government/i.test(r.notes) && (
          <span className="chip warn">out of scope: government-data carve-out</span>
        )}
        {/reference_chase/i.test(r.notes) && (
          <span className="chip new">NEW evidence · via reference-chase</span>
        )}
        {(r.source_urls?.length ?? 0) > 1 && (
          <span className="chip">consolidated across {r.source_urls.length} sources</span>
        )}
      </div>
      {r.raw_context && (
        <details className="rd-context">
          <summary>raw source context (the window the mapping was drawn from)</summary>
          <pre>{r.raw_context}</pre>
        </details>
      )}
    </div>
  );
}

type Tab = "pipeline" | "provisions" | "sources" | "score" | "baseline";
type InputMode = "discover" | "paste";

export function App() {
  const [country, setCountry] = useState("SG");
  const [pillar, setPillar] = useState(6);
  const [inputMode, setInputMode] = useState<InputMode>("discover");
  const [provisionText, setProvisionText] = useState("");
  const [result, setResult] = useState<PipelineResult | null>(null);
  const [discover, setDiscover] = useState<DiscoverResult>({ sources: [], documents: [] });
  const [busy, setBusy] = useState(false); // a streamed run is in flight
  const [thinking, setThinking] = useState(false); // waiting on the model at the Map stage
  const [liveMaps, setLiveMaps] = useState(0); // provisions mapped so far (live)
  const [liveCards, setLiveCards] = useState<LiveMapping[]>([]); // mapping.verified payloads, live
  const [skipped, setSkipped] = useState<SkippedSource[]>([]); // quarantined / fetch / extract failures
  const [fetchInfo, setFetchInfo] = useState<Record<string, FetchInfo>>({}); // per-URL fetch provenance
  const [config, setConfig] = useState<RunConfig | null>(null); // real backend adapter wiring
  const [stage, setStage] = useState(-1); // -1 idle · 0..4 the active pipeline stage
  const [shownSources, setShownSources] = useState(0);
  const [shownMappings, setShownMappings] = useState(0);
  const [audit, setAudit] = useState<OutputRow | null>(null);
  const [ocrDoc, setOcrDoc] = useState<ExtractedDoc | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [engine, setEngine] = useState<"stub" | "live">("stub");
  const [source, setSource] = useState<"offline" | "live">("offline");
  const [cache, setCache] = useState<"on" | "off">("on"); // off = fresh run (bypass both caches)
  const [gold, setGold] = useState<GoldResult | null>(null);
  const [openRow, setOpenRow] = useState<number | null>(null);
  const [tab, setTab] = useState<Tab>("pipeline");
  const [indicators, setIndicators] = useState<Record<string, { name: string; definition: string }>>({});
  const [rowFilter, setRowFilter] = useState<"all" | "flagged" | "review" | "mined">("all");
  const loadRef = useRef<HTMLInputElement>(null);
  const [runSeed, setRunSeed] = useState(0x5eed); // per-run heron signature seed
  const [theme, toggleTheme] = useTheme();
  const endRef = useRef<HTMLDivElement>(null);
  // Monotonic run id: every new run bumps it, so a still-in-flight previous run
  // (its SSE events and its post-stream reveal) is ignored instead of bleeding its
  // sources/rows into the new run's display (#UI-race). The AbortController tears
  // down the previous stream so a live crawl also stops fetching.
  const runGenRef = useRef(0);
  const runAbortRef = useRef<AbortController | null>(null);

  const running = busy || (stage >= 0 && stage < 4);
  const live = source === "live";
  const phase = derivePhase(stage, thinking, Boolean(result));
  const started = running || Boolean(result);
  const paste = inputMode === "paste";

  // Escape closes the topmost drawer (audit / OCR) — judges reach for it instinctively.
  useEffect(() => {
    if (!audit && !ocrDoc) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setAudit((a) => (a ? null : a));
      if (!audit) setOcrDoc(null); // audit sits above the OCR drawer; close one per press
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [audit, ocrDoc]);

  // Follow the run on the Pipeline tab: keep the newest revealed step in view.
  useEffect(() => {
    if (tab === "pipeline" && (stage >= 0 || thinking))
      endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [stage, shownSources, shownMappings, thinking, tab]);

  // Real backend wiring (which crawler/search/llm/taxonomy the server actually runs),
  // so the badge reflects server reality rather than only the client toggle.
  useEffect(() => {
    getConfig().then(setConfig).catch(() => undefined);
    // Human-readable indicator names/definitions for the results table (#UI-a).
    getIndicators()
      .then((list) => {
        const map: Record<string, { name: string; definition: string }> = {};
        for (const i of list) map[i.code] = { name: i.name, definition: i.definition };
        setIndicators(map);
      })
      .catch(() => undefined);
  }, []);

  // Shared reset + seed for both run paths. Returns this run's generation id;
  // callers pass it to their async continuations so a superseded run goes silent.
  function beginRun(): number {
    runAbortRef.current?.abort(); // tear down any previous in-flight stream
    runAbortRef.current = new AbortController();
    const gen = ++runGenRef.current;
    setError(null);
    setResult(null);
    setDiscover({ sources: [], documents: [] });
    setGold(null);
    setOpenRow(null);
    setShownSources(0);
    setShownMappings(0);
    setLiveMaps(0);
    setLiveCards([]);
    setSkipped([]);
    setFetchInfo({});
    setThinking(false);
    setBusy(true);
    setTab("pipeline");
    setRunSeed((Date.now() >>> 0) ^ hashStr(`${country}|${pillar}|${inputMode}`));
    return gen;
  }

  // A run continuation is stale once a newer run has begun — its state writes must
  // be dropped so it can't overwrite the current run's display.
  const isStale = (gen: number) => gen !== runGenRef.current;

  // Reveal the verified mapping cards, then walk Verify → Export, then jump to the
  // deliverable (Provisions) so the run ends on the result table.
  async function finishReveal(res: PipelineResult, gen: number) {
    if (isStale(gen)) return;
    setResult(res);
    getGold(country, pillar)
      .then((g) => !isStale(gen) && setGold(g))
      .catch(() => undefined); // recall readout is best-effort (needs the gold DB)
    // One card at a time, but bounded: many cards share a fixed reveal budget so
    // a big economy never turns the close of the run into a slideshow.
    const perCard = Math.min(420, Math.max(140, 3200 / Math.max(1, res.verified.length)));
    for (let i = 1; i <= res.verified.length; i++) {
      if (isStale(gen)) return;
      setShownMappings(i);
      await sleep(perCard);
    }
    if (isStale(gen)) return;
    setStage(3); // Verify
    await sleep(1400);
    if (isStale(gen)) return;
    setStage(4); // Export
    // Let "Export" land before leaving the pipeline view — the jump cut straight
    // to the table was the single most disorienting beat of the run.
    await sleep(1600);
    if (isStale(gen)) return;
    setTab((t) => (t === "pipeline" ? "provisions" : t));
  }

  // Raw-provision mode: map a pasted clause directly (POST /api/run), skipping
  // discovery — so there is no SSE phase; we jump straight to Map.
  async function runPaste(gen: number) {
    setStage(2); // Map
    setThinking(true);
    try {
      const res = await runPipeline(country, pillar, {
        llm: engine === "live" ? "gemini" : "stub",
        provisionText: provisionText.trim(),
        noCache: cache === "off",
      });
      if (isStale(gen)) return;
      setBusy(false);
      setThinking(false);
      await finishReveal(res, gen);
    } catch (e) {
      if (isStale(gen)) return;
      setBusy(false);
      setThinking(false);
      setError(e instanceof Error ? e.message : String(e));
      setStage(-1);
    }
  }

  async function onRun() {
    const gen = beginRun();
    if (paste) {
      if (!provisionText.trim()) {
        setBusy(false);
        setError("Paste a legal clause to map, or switch to “Discover a country”.");
        setStage(-1);
        return;
      }
      await runPaste(gen);
      return;
    }
    setStage(0); // Discover

    // Live stream: the backend pushes each gated source, extracted document and
    // verified mapping as the crawl produces it, then a final `result` event.
    const sources: DiscoveredSource[] = [];
    const documents: ExtractedDoc[] = [];
    const cards: LiveMapping[] = [];
    const skips: SkippedSource[] = [];
    const fetches: Record<string, FetchInfo> = {};
    let finalResult: PipelineResult | null = null;
    let streamError: string | null = null;
    let mapped = 0;

    // Presentation pacing: a cached/offline replay delivers the whole stream in
    // under a second, which made the pipeline view churn unreadably (sources
    // jumping 0→N, stages leapfrogging). Events queue up and are shown no faster
    // than a readable floor; gaps in a genuinely live run pass through untouched.
    const MAJOR_FLOOR_MS = 380; // a new source / document / verified mapping
    const MINOR_FLOOR_MS = 140; // fetch provenance chips, skip notes
    let lastShownAt = 0;
    let dead = false; // the stream errored — queued events must not repaint
    let chain: Promise<void> = Promise.resolve();
    function onEvent(ev: StreamEvent) {
      chain = chain.then(async () => {
        if (dead || isStale(gen)) return;
        const minor =
          ev.type === "discovery.fetch" ||
          ev.type === "discovery.quarantined" ||
          ev.type === "discovery.fetch_failed" ||
          ev.type === "discovery.extract_failed";
        const control = ev.type === "result" || ev.type === "error";
        const floor = control ? 0 : minor ? MINOR_FLOOR_MS : MAJOR_FLOOR_MS;
        const wait = lastShownAt + floor - Date.now();
        if (wait > 0) await sleep(wait);
        if (dead || isStale(gen)) return;
        applyEvent(ev);
        if (!control) lastShownAt = Date.now();
      });
    }

    function applyEvent(ev: StreamEvent) {
      if (isStale(gen)) return; // a newer run superseded this stream — drop its events
      switch (ev.type) {
        case "discovery.source":
          sources.push(ev as unknown as DiscoveredSource);
          setDiscover({ sources: [...sources], documents: [...documents] });
          setShownSources(sources.length);
          break;
        case "discovery.document":
          documents.push(ev as unknown as ExtractedDoc);
          setDiscover({ sources: [...sources], documents: [...documents] });
          setStage((s) => Math.max(s, 1)); // Extract
          break;
        // Fetch provenance: how each URL was obtained + the good-citizen signals.
        case "discovery.fetch":
          fetches[String(ev.url ?? "")] = {
            served_via: ev.served_via as string | null,
            robots_allowed: ev.robots_allowed as boolean | null,
            crawl_delay_s: ev.crawl_delay_s as number | null,
            throttle_wait_s: ev.throttle_wait_s as number | null,
          };
          setFetchInfo({ ...fetches });
          break;
        // Crawl resilience: a source fetched/judged but not mapped — show it was
        // handled, not silently dropped.
        case "discovery.quarantined":
          skips.push({ url: String(ev.url ?? ""), reason: String(ev.reason ?? "quarantined") });
          setSkipped([...skips]);
          break;
        case "discovery.fetch_failed":
          skips.push({ url: String(ev.url ?? ""), reason: `fetch failed: ${ev.error ?? ""}` });
          setSkipped([...skips]);
          break;
        case "discovery.extract_failed":
          skips.push({ url: String(ev.url ?? ""), reason: `extract failed: ${ev.error ?? ""}` });
          setSkipped([...skips]);
          break;
        case "mapping.verified":
          mapped += 1;
          setLiveMaps(mapped);
          cards.push(ev as unknown as LiveMapping); // full payload → live cards
          setLiveCards([...cards]);
          setStage((s) => Math.max(s, 2)); // Map
          setThinking(true);
          break;
        case "result":
          finalResult = ev.result as PipelineResult;
          break;
        case "error":
          streamError = String(ev.detail ?? "run failed");
          break;
      }
    }

    try {
      await streamRun(
        country,
        pillar,
        engine === "live" ? "gemini" : "stub",
        source === "live" ? "playwright" : "fixture",
        onEvent,
        { noCache: cache === "off", signal: runAbortRef.current?.signal },
      );
      await chain; // the stream is closed, but the paced replay may still be showing it
    } catch (e) {
      dead = true; // stop any queued events from repainting over the error state
      if (isStale(gen)) return; // superseded (incl. our own abort) — stay silent
      setBusy(false);
      setThinking(false);
      setError(e instanceof Error ? e.message : String(e));
      setStage(-1);
      return;
    }

    if (isStale(gen)) return; // a newer run began while this stream was finishing
    setBusy(false);
    setThinking(false);
    if (streamError) {
      setError(streamError);
      setStage(-1);
      return;
    }
    if (!finalResult) {
      setStage(-1);
      return;
    }
    await finishReveal(finalResult, gen);
  }

  const reviewN = result?.verified.filter((v) => v.status === "review").length ?? 0;
  const rejectedN = result?.verified.filter((v) => v.status === "rejected").length ?? 0;

  // Recall: gold indicators (Round 1 DB) covered by the run — matching eval/run.py
  // EXACTLY: a code is covered by a MINED row, or by a synthesized absence row
  // (#49) when gold itself scores that code as a genuine absence (polarity-aware,
  // served via gold.absence_codes). An absence row for a gold-PRESENT indicator
  // still counts as a miss — absence rows never inflate recall.
  const goldCodes = gold?.available ? gold.codes : [];
  const goldAbsence = new Set(gold?.absence_codes ?? []);
  const evidencedRows = result
    ? result.rows.filter((r) => r.served_by !== "absence-synthesis")
    : [];
  const absenceRowCodes = new Set(
    (result?.rows ?? []).filter((r) => r.served_by === "absence-synthesis").map((r) => r.indicator_id),
  );
  const covers = (c: string) =>
    evidencedRows.some((r) => r.indicator_id === c) ||
    (goldAbsence.has(c) && absenceRowCodes.has(c));
  const coveredCodes = result ? goldCodes.filter(covers) : [];
  const missingCodes = result ? goldCodes.filter((c) => !covers(c)) : [];
  const recallPct = goldCodes.length
    ? Math.round((coveredCodes.length / goldCodes.length) * 100)
    : null;

  const newN = result?.rows.filter((r) => r.discovery_tag === "NEW").length ?? 0;
  const quarantinedN = result?.sources.filter((s) => s.authority_status === "quarantined").length ?? 0;

  const TABS: { id: Tab; label: string; count?: number | null }[] = [
    { id: "pipeline", label: "Pipeline" },
    { id: "provisions", label: "Provisions", count: result?.rows.length ?? null },
    { id: "sources", label: "Sources", count: (result?.sources.length ?? discover.sources.length) || null },
    { id: "score", label: "RDTII Score" },
    { id: "baseline", label: "Baseline check", count: result?.baseline_discrepancies?.length || null },
  ];

  // Import/replay a prior run's exported JSON (#UI-c): the download IS the
  // PipelineResult state, so it round-trips without a backend call.
  function onLoadRun(file: File) {
    const gen = ++runGenRef.current; // supersede any in-flight run
    runAbortRef.current?.abort();
    file
      .text()
      .then((txt) => {
        const parsed = JSON.parse(txt) as PipelineResult;
        if (!parsed || !Array.isArray(parsed.rows) || !parsed.country || !parsed.pillar)
          throw new Error("not an ARDEA run export");
        // Tolerate partial/older exports: default the collections the UI dereferences,
        // so a hand-trimmed JSON degrades gracefully instead of crashing the KPIs.
        parsed.verified ??= [];
        parsed.sources ??= [];
        parsed.cost ??= { model_version: "unknown (imported run)", usd: 0, seconds: 0, documents: 0 };
        if (gen !== runGenRef.current) return;
        setError(null);
        setBusy(false);
        setThinking(false);
        setDiscover({ sources: [], documents: [] });
        setLiveCards([]);
        setSkipped([]);
        setCountry(parsed.country);
        setPillar(parsed.pillar);
        setResult(parsed);
        setShownMappings(parsed.verified?.length ?? 0);
        setStage(4);
        setOpenRow(null);
        setRowFilter("all");
        setGold(null);
        getGold(parsed.country, parsed.pillar)
          .then((g) => gen === runGenRef.current && setGold(g))
          .catch(() => undefined);
        setTab("provisions");
      })
      .catch(() => setError("Could not load that file — expected an ARDEA run JSON export."));
  }

  function onTabKey(e: ReactKeyboardEvent, i: number) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = (i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length;
    setTab(TABS[next].id);
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <Logo phase={phase} seed={runSeed} />
            <div className="brand-text">
              <h1>ARDEA</h1>
              <p className="tagline">Autonomous Regulatory Discovery &amp; Evidence Analyser</p>
            </div>
          </div>
          <div className="topbar-actions">
            <span
              className={`badge-offline${live ? " live" : ""}`}
              title={`source: ${live ? "live crawl (real gov portals)" : "offline fixtures"} · mapper: ${engine === "live" ? "AI" : "stub"}`}
            >
              {live && <span className="live-dot" />}
              {live ? "Live crawl" : "Offline · $0.00"}
            </span>
            <input
              ref={loadRef}
              type="file"
              accept="application/json,.json"
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onLoadRun(f);
                e.currentTarget.value = ""; // allow re-loading the same file
              }}
            />
            <button
              className="ghost-sm"
              onClick={() => loadRef.current?.click()}
              disabled={running}
              title="Replay a previously exported run JSON — no backend needed"
            >
              ⤒ Load run
            </button>
            <button
              className="theme-toggle"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
              title="Toggle light / dark"
            >
              <ThemeIcon theme={theme} />
            </button>
          </div>
        </div>
      </header>

      <main className="app">
        {source === "live" && engine === "stub" && (
          <div className="stub-live-warn" role="alert">
            ⚠ Live crawl with the <b>deterministic stub</b> mapper: the stub is keyword-only and
            calibrated for the bundled corpus — on full live statutes it over-maps (noisy rows).
            For a live run, switch <b>Engine → AI</b>; the stub is meant for the offline demo.
          </div>
        )}
        <section className="commandbar">
          <div className="modebar" role="tablist" aria-label="Input mode">
            <button
              role="tab"
              aria-selected={!paste}
              className={`mode-btn${!paste ? " on" : ""}`}
              onClick={() => {
                setInputMode("discover");
                setError(null); // drop a stale paste-mode error when switching
              }}
              disabled={running}
            >
              Discover a country
            </button>
            <button
              role="tab"
              aria-selected={paste}
              className={`mode-btn${paste ? " on" : ""}`}
              onClick={() => {
                setInputMode("paste");
                setError(null);
              }}
              disabled={running}
              title="Map a single clause you paste — skips discovery"
            >
              Paste a clause
            </button>
          </div>

          {paste ? (
            <div className="controls paste-controls">
              <label className="field grow">
                <span className="lab">Legal clause</span>
                <textarea
                  className="clause-in"
                  value={provisionText}
                  onChange={(e) => setProvisionText(e.target.value)}
                  placeholder="Paste a statutory clause (e.g. “An organisation must not transfer personal data outside Singapore unless…”). ARDEA maps it directly to the RDTII indicators."
                  maxLength={20000}
                  rows={4}
                  disabled={running}
                />
              </label>
              <div className="paste-side">
                <label className="field">
                  <span className="lab">Economy label</span>
                  <input
                    className="country-in slim"
                    value={country}
                    onChange={(e) => setCountry(e.target.value)}
                    placeholder="e.g. Thailand"
                    disabled={running}
                  />
                </label>
                <label className="field">
                  <span className="lab">RDTII pillar</span>
                  <select value={pillar} onChange={(e) => setPillar(Number(e.target.value))} disabled={running}>
                    <option value={6}>Pillar 6: Cross-border data</option>
                    <option value={7}>Pillar 7: Domestic data protection</option>
                  </select>
                </label>
                <label className="field">
                  <span className="lab">Engine</span>
                  <div className="seg">
                    <button className={`seg-btn${engine === "stub" ? " on" : ""}`} onClick={() => setEngine("stub")} disabled={running} title="Deterministic offline model, instant and $0.00">
                      Stub
                    </button>
                    <button className={`seg-btn${engine === "live" ? " on" : ""}`} onClick={() => setEngine("live")} disabled={running} title="Live AI model (requires an API key on the server)">
                      AI
                    </button>
                  </div>
                </label>
                <button className="run" onClick={onRun} disabled={running}>
                  {running ? "Mapping…" : "Map clause"}
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="controls">
                <label className="field grow">
                  <span className="lab">Economy</span>
                  <input
                    className="country-in"
                    value={country}
                    onChange={(e) => setCountry(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && !running && onRun()}
                    placeholder="e.g. SG, Singapore, australia…"
                    disabled={running}
                  />
                </label>
                <label className="field">
                  <span className="lab">RDTII pillar</span>
                  <select value={pillar} onChange={(e) => setPillar(Number(e.target.value))} disabled={running}>
                    <option value={6}>Pillar 6: Cross-border data</option>
                    <option value={7}>Pillar 7: Domestic data protection</option>
                  </select>
                </label>
                <label className="field">
                  <span className="lab">Source</span>
                  <div className="seg">
                    <button className={`seg-btn${source === "offline" ? " on" : ""}`} onClick={() => setSource("offline")} disabled={running} title="Bundled fixtures — instant, fully offline, $0.00">
                      Offline
                    </button>
                    <button className={`seg-btn${source === "live" ? " on" : ""}`} onClick={() => setSource("live")} disabled={running} title="Crawl the real SG/AU/MY government portals live (needs Playwright on the server)">
                      Live
                    </button>
                  </div>
                </label>
                <label className="field">
                  <span className="lab">Engine</span>
                  <div className="seg">
                    <button className={`seg-btn${engine === "stub" ? " on" : ""}`} onClick={() => setEngine("stub")} disabled={running} title="Deterministic offline model, instant and $0.00">
                      Stub
                    </button>
                    <button className={`seg-btn${engine === "live" ? " on" : ""}`} onClick={() => setEngine("live")} disabled={running} title="Live AI model (requires an API key on the server)">
                      AI
                    </button>
                  </div>
                </label>
                <label className="field">
                  <span className="lab">Cache</span>
                  <div className="seg">
                    <button className={`seg-btn${cache === "on" ? " on" : ""}`} onClick={() => setCache("on")} disabled={running} title="Reuse cached fetches + AI responses — instant re-runs, no tokens spent">
                      On
                    </button>
                    <button className={`seg-btn${cache === "off" ? " on" : ""}`} onClick={() => setCache("off")} disabled={running} title="Fresh run: re-crawl every page and re-call the AI (bypass both caches)">
                      Off · fresh
                    </button>
                  </div>
                </label>
                <button className="run" onClick={onRun} disabled={running}>
                  {running ? "Running…" : "Run analysis"}
                </button>
              </div>
              <div className="chips-row">
                <span className="lab">quick pick</span>
                {COUNTRIES.map((c) => {
                  const active =
                    country.trim().toUpperCase() === c ||
                    country.trim().toLowerCase() === officialName(c).toLowerCase();
                  return (
                    <button
                      key={c}
                      className={`chip${active ? " on" : ""}`}
                      onClick={() => setCountry(officialName(c))}
                      disabled={running}
                      title={`${officialName(c)} (${c})`}
                    >
                      {CHIP_NAMES[c] ?? officialName(c)}
                    </button>
                  );
                })}
              </div>
            </>
          )}
        </section>

        {error && <div className="error">{error}</div>}

        {!started && (
          <section className="intro">
            <h2>How it works</h2>
            <p>
              ARDEA reads a country’s data-protection &amp; digital-trade laws and pinpoints the exact
              legal clause that answers each official <b>RDTII</b> indicator, attaching a
              <b> word-for-word quote</b> to every answer, so nothing is invented.
            </p>
            <ol className="how">
              <li>
                <b>Pick an economy</b> above (start with the <b>SG</b> chip · Pillar 6) and press
                <b> Run analysis</b> — or switch to <b>Paste a clause</b> to map a single provision.
              </li>
              <li>
                <b>Watch it work:</b> the heron mark animates through each stage as ARDEA finds official
                government sources, reads the law, maps clauses to indicators, and checks every quote
                against the real document.
              </li>
              <li>
                <b>Explore the result:</b> tabs for the live <b>Pipeline</b>, the <b>Provisions</b> table
                (download as CSV/JSON), the discovered <b>Sources</b>, and the <b>RDTII Score</b> — every
                row’s quote guaranteed to exist in the source.
              </li>
            </ol>
            <p className="muted small">
              Runs <b>fully offline</b> on your machine: no API keys, no internet, <b>$0.00</b>.
            </p>
          </section>
        )}

        {started && (
          <>
            <section className="kpis" aria-label="Run summary">
              <Kpi value={result ? result.rows.length : shownSources || liveMaps} label={result ? "provisions" : running ? "in progress" : "provisions"} />
              <Kpi value={result ? newN : "—"} label="NEW evidence" accent="new" sub="beyond the sample kit" />
              <Kpi value={result ? result.sources.length : discover.sources.length} label="sources" />
              <Kpi value={result ? quarantinedN : "—"} label="quarantined" accent="bad" />
              {recallPct !== null && (
                <Kpi value={`${coveredCodes.length}/${goldCodes.length}`} label="gold recall" accent="new" sub={`${recallPct}%`} />
              )}
              {result?.pillar_score && (
                <Kpi value={result.pillar_score.score.toFixed(2)} label={`RDTII P${result.pillar_score.pillar}`} sub="0 open · 1 restrictive" />
              )}
              <Kpi value={result ? `${result.cost.seconds.toFixed(1)}s` : "…"} label="processing time" />
              {result && (
                <Kpi value={`$${result.cost.usd.toFixed(4)}`} label={`cost · ${modelProvenance(result.cost.model_version).model}`} />
              )}
            </section>

            <nav className="tabs" role="tablist" aria-label="Result views">
              {TABS.map((t, i) => (
                <button
                  key={t.id}
                  role="tab"
                  aria-selected={tab === t.id}
                  className={`tab${tab === t.id ? " on" : ""}`}
                  onClick={() => setTab(t.id)}
                  onKeyDown={(e) => onTabKey(e, i)}
                  tabIndex={tab === t.id ? 0 : -1}
                >
                  {t.label}
                  {t.count != null && <span className="tab-count">{t.count}</span>}
                  {t.id === "pipeline" && running && <span className="live-dot" />}
                </button>
              ))}
            </nav>

            <div className="tabpanels">
              {/* ===== Pipeline ===== */}
              {tab === "pipeline" && (
                <section className="tabpanel" role="tabpanel">
                  <div className="pipeline">
                    {STAGES.map((s, i) => (
                      <div
                        key={s}
                        className={`stage${i <= stage ? " active" : ""}${i === stage && stage < 4 ? " current" : ""}`}
                      >
                        <span className="dot" />
                        <span>{s}</span>
                      </div>
                    ))}
                  </div>

                  {paste && (
                    <div className="extract-line">
                      Raw-provision mode — <b>discovery skipped</b>, the pasted clause is mapped directly
                      to the RDTII indicators, then verbatim-checked.
                    </div>
                  )}

                  {/* 1 · Discover */}
                  {!paste && stage >= 0 && shownSources > 0 && (
                    <section className="panel">
                      <h2>
                        <span className="num">1</span> Discover{" "}
                        <span className="hint">seed + crawl + reference-chase, gated to authoritative gov sources</span>
                        <span className="spacer" />
                        {busy && stage < 2 && (
                          <span className="live-tag">
                            <span className="live-dot" /> crawling · {discover.sources.length} found
                          </span>
                        )}
                      </h2>
                      <div className="sources">
                        {discover.sources.slice(0, shownSources).map((s, i) => (
                          <SourceCard key={i} s={s} info={fetchInfo[s.url]} />
                        ))}
                      </div>
                    </section>
                  )}

                  {/* 2 · Extract */}
                  {!paste && stage >= 1 && (
                    <section className="panel">
                      <h2>
                        <span className="num">2</span> Extract{" "}
                        <span className="hint">fetch → type-route (HTML / PDF / OCR) → chunk at article boundaries</span>
                      </h2>
                      <div className="extract-line">
                        <b>{discover.documents.length}</b> binding document
                        {discover.documents.length === 1 ? "" : "s"} fetched and chunked at article boundaries.
                        Guidance &amp; quarantined sources are kept for context but never mapped.
                      </div>
                      <ul className="doc-list">
                        {discover.documents.map((d, i) => (
                          <li className="doc" key={i}>
                            <span className={`pill doc-type ${d.doc_type}`}>{DOC_TYPE_LABEL[d.doc_type] ?? d.doc_type}</span>
                            <SourceLink url={d.source_url}>{d.title}</SourceLink>
                            {d.page_count != null && d.doc_type !== "html" && (
                              <span className="doc-meta">
                                {d.page_count} page{d.page_count === 1 ? "" : "s"}
                              </span>
                            )}
                            {d.doc_type === "pdf_scanned" && d.ocr_cer != null && <CerBadge cer={d.ocr_cer} />}
                            {d.served_via && (
                              <span className={`pill served ${d.served_via === "bundled_fallback" ? "warn" : ""}`} title="how the document was fetched">
                                {SERVED_LABEL[d.served_via] ?? d.served_via}
                              </span>
                            )}
                            {d.doc_type === "pdf_scanned" && (
                              <button className="ghost-sm" onClick={() => setOcrDoc(d)}>
                                See the OCR ↗
                              </button>
                            )}
                          </li>
                        ))}
                      </ul>
                    </section>
                  )}

                  {/* 3 · Map  &  4 · Verify (same cards; the verdict appears at Verify) */}
                  {stage >= 2 && (
                    <section className="panel">
                      <h2>
                        <span className="num">{stage >= 3 ? "4" : "3"}</span> {stage >= 3 ? "Verify" : "Map"}{" "}
                        <span className="hint">
                          {stage >= 3
                            ? "deterministic verbatim string-match; a citation that isn’t in the source is rejected"
                            : "schema-constrained model maps each provision to an indicator"}
                        </span>
                      </h2>
                      {thinking && (
                        <div className="thinking">
                          <span className="spinner" />
                          <span>
                            {engine === "live"
                              ? "The model is reading the provisions and mapping them to indicators"
                              : "Mapping provisions to indicators"}
                            <span className="dots">
                              <i>.</i>
                              <i>.</i>
                              <i>.</i>
                            </span>
                            {liveMaps > 0 && <span className="live-count"> · {liveMaps} mapped</span>}
                          </span>
                        </div>
                      )}
                      {/* Live cards: each provision appears as the mapping.verified event arrives. */}
                      {!result && liveCards.length > 0 && (
                        <div className="mappings">
                          {liveCards.map((m, i) => (
                            <LiveCard key={i} m={m} />
                          ))}
                        </div>
                      )}
                      {!thinking && result && (
                        <>
                          {stage >= 3 && (
                            <div className="extract-line verify-line">
                              <b>{result.verified.length}</b> citations checked against the source text ·{" "}
                              <b>{reviewN}</b> queued for review · <b>{rejectedN}</b> rejected. No paraphrase
                              survives.
                            </div>
                          )}
                          <div className="mappings">
                            {result.verified.slice(0, shownMappings).map((v, i) => (
                              <MappingCard key={i} v={v} verified={stage >= 3} system={config?.mapping_system} />
                            ))}
                          </div>
                        </>
                      )}
                    </section>
                  )}

                  {/* 5 · Export → points to the Provisions tab */}
                  {stage >= 4 && result && (
                    <section className="panel">
                      <h2>
                        <span className="num">5</span> Export{" "}
                        <span className="hint">official submission rows are ready</span>
                      </h2>
                      <div className="extract-line export-line">
                        <b>{result.rows.length}</b> provision{result.rows.length === 1 ? "" : "s"} exported.{" "}
                        <button className="link-btn" onClick={() => setTab("provisions")}>
                          Open the Provisions table →
                        </button>
                      </div>
                    </section>
                  )}
                  <div ref={endRef} />
                </section>
              )}

              {/* ===== Provisions ===== */}
              {tab === "provisions" && (
                <section className="tabpanel" role="tabpanel">
                  {!result ? (
                    <div className="empty-note">The provisions table appears once the run completes.</div>
                  ) : (
                    <>
                      <div className="panel-bar">
                        <h2 className="panel-bar-title">
                          Provisions <span className="hint">click a row for full detail, or verify to see the citation in source</span>
                        </h2>
                        {result.rows.length > 0 && (
                          <div className="dl-group">
                            <button className="ghost-sm" title="Official 13-column RDTII submission (policy judge)" onClick={() => download(`${result.country}_P${result.pillar}.csv`, toOfficialCsv(result), "text/csv")}>
                              ↓ CSV
                            </button>
                            <button className="ghost-sm" title="Extended 20-column view (technical judge): + Pillar / Coverage / Sector / Relevance / RDTII Score / Flag / Needs Verification" onClick={() => download(`${result.country}_P${result.pillar}_extended.csv`, toExtendedCsv(result), "text/csv")}>
                              ↓ CSV (extended)
                            </button>
                            <button className="ghost-sm" onClick={() => download(`${result.country}_P${result.pillar}.json`, JSON.stringify(result, null, 2), "application/json")}>
                              ↓ JSON
                            </button>
                          </div>
                        )}
                      </div>
                      {result.rows.length > 0 && (
                        <div className="row-filter" role="tablist" aria-label="Row filter">
                          {(
                            [
                              ["all", `All (${result.rows.length})`],
                              ["mined", `Mined (${result.rows.filter((r) => r.served_by !== "absence-synthesis").length})`],
                              ["flagged", `Flagged (${result.rows.filter((r) => r.flag_for_review).length})`],
                              ["review", `Needs verification (${result.rows.filter((r) => r.needs_verification).length})`],
                            ] as const
                          ).map(([id, label]) => (
                            <button
                              key={id}
                              role="tab"
                              aria-selected={rowFilter === id}
                              className={`mode-btn slim${rowFilter === id ? " on" : ""}`}
                              onClick={() => {
                                setRowFilter(id);
                                setOpenRow(null); // indices change with the filter
                              }}
                            >
                              {label}
                            </button>
                          ))}
                        </div>
                      )}
                      {result.rows.length === 0 ? (
                        <div className="empty-note">
                          {paste ? (
                            <>
                              The mapper found no Pillar {result.pillar} provision in the pasted
                              clause. The <b>Stub</b> engine only matches an indicator&rsquo;s exact
                              keyword phrases — switch <b>Engine → AI</b> to map by meaning, and
                              check the clause concerns Pillar {result.pillar}.
                            </>
                          ) : (
                            <>
                              No mappable provisions were found for <b>{officialName(result.country)}</b> · Pillar {result.pillar}{" "}
                              in the bundled offline corpus. The offline demo ships authoritative-source fixtures
                              for <b>all 11 target economies</b> (SG, AU, MY, TH, CN, IN, ID, RU, LA, MN, TL);
                              check the economy spelling, or switch <b>Source → Live</b> to crawl beyond the corpus.
                            </>
                          )}
                        </div>
                      ) : (
                        <div className="table-wrap">
                          <table>
                            <thead>
                              <tr>
                                <th>Indicator</th>
                                <th>Coverage</th>
                                <th>Article</th>
                                <th>Tag</th>
                                <th>Verbatim snippet</th>
                                <th>Conf.</th>
                                <th>Rel.</th>
                                <th>Score</th>
                                <th>Audit</th>
                              </tr>
                            </thead>
                            <tbody>
                              {result.rows
                                .filter((r) =>
                                  rowFilter === "all"
                                    ? true
                                    : rowFilter === "mined"
                                      ? r.served_by !== "absence-synthesis"
                                      : rowFilter === "flagged"
                                        ? r.flag_for_review
                                        : r.needs_verification,
                                )
                                .map((r, i) => (
                                <Fragment key={i}>
                                  <tr className={`prov-row${openRow === i ? " open" : ""}`} onClick={() => setOpenRow(openRow === i ? null : i)}>
                                    <td>
                                      <code>{r.indicator_id}</code>
                                      {r.flag_for_review && <span className="flag-dot" title="flagged for review">●</span>}
                                      {indicators[r.indicator_id] && (
                                        <span className="ind-name" title={indicators[r.indicator_id].definition}>
                                          {indicators[r.indicator_id].name}
                                        </span>
                                      )}
                                    </td>
                                    <td>
                                      {r.coverage !== "unknown" ? r.coverage : "—"}
                                      {(r.source_urls?.length ?? 0) > 1 && (
                                        <span className="multi-badge" title="consolidated across multiple laws/URLs">
                                          +{r.source_urls.length - 1}
                                        </span>
                                      )}
                                    </td>
                                    <td>{r.article_section}</td>
                                    <td>
                                      <span className={`tag ${r.discovery_tag}`}>{r.discovery_tag}</span>
                                    </td>
                                    <td className="snippet">
                                      {r.verbatim_snippet ? (
                                        <>“{r.verbatim_snippet}”</>
                                      ) : r.served_by === "absence-synthesis" ? (
                                        <span className="absence-note" title={r.mapping_rationale}>
                                          no qualifying provision found — the score records the
                                          absence, citing {r.law_name || "the general law"}
                                        </span>
                                      ) : (
                                        "—"
                                      )}
                                    </td>
                                    <td>{r.confidence?.toFixed(2) ?? "n/a"}</td>
                                    <td>{r.relevance?.toFixed(2) ?? "—"}</td>
                                    <td>{r.rdtii_score != null ? r.rdtii_score.toFixed(2) : "—"}</td>
                                    <td className="audit-cell">
                                      <button
                                        className="link-btn"
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          setAudit(r);
                                        }}
                                      >
                                        verify ↗
                                      </button>
                                      <span className="chev">{openRow === i ? "▾" : "▸"}</span>
                                    </td>
                                  </tr>
                                  {openRow === i && (
                                    <tr className="detail-row">
                                      <td colSpan={9}>
                                        <RowDetail r={r} onAudit={() => setAudit(r)} />
                                      </td>
                                    </tr>
                                  )}
                                </Fragment>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </>
                  )}
                </section>
              )}

              {/* ===== Baseline check (#94 — error-checking the organiser inventory) ===== */}
              {tab === "baseline" && (
                <section className="tabpanel" role="tabpanel">
                  {!result ? (
                    <div className="empty-note">Run an economy first — the baseline check accompanies each run.</div>
                  ) : result.baseline_discrepancies === undefined ? (
                    <div className="empty-note">
                      This run carries no baseline-check data — the backend predates the feature
                      (restart <code>./run.sh</code>) or the run was loaded from an older export.
                    </div>
                  ) : result.baseline_discrepancies.length === 0 ? (
                    <div className="empty-note">
                      0 discrepancies: every law in the organisers' Round-1 baseline for{" "}
                      <b>{officialName(result.country)}</b> is cited from an official source — or the untracked
                      inventory file is not present on this machine.
                    </div>
                  ) : (
                    <>
                      <div className="panel-bar">
                        <h2 className="panel-bar-title">
                          Baseline error-check{" "}
                          <span className="hint">
                            citation-quality issues found in the organisers' own Round-1 legal inventory — the
                            "error-checking" half of the Malaysia task
                          </span>
                        </h2>
                        <div className="dl-group">
                          <button
                            className="ghost-sm"
                            onClick={() =>
                              download(
                                `${result.country}_baseline_discrepancies.csv`,
                                serialiseCsv(
                                  ["Economy", "Law", "Issue", "Baseline URL", "Baseline Host", "Detail", "Suggested Official Source"],
                                  (result.baseline_discrepancies ?? []).map((d) => [
                                    d.economy, d.law, d.issue, d.baseline_url, d.baseline_host, d.detail, d.suggested_official_source,
                                  ]),
                                ),
                                "text/csv",
                              )
                            }
                          >
                            ↓ CSV
                          </button>
                        </div>
                      </div>
                      <div className="table-wrap">
                        <table>
                          <thead>
                            <tr>
                              <th>Law</th>
                              <th>Issue</th>
                              <th>Baseline host</th>
                              <th>Detail</th>
                              <th>Use instead</th>
                            </tr>
                          </thead>
                          <tbody>
                            {(result.baseline_discrepancies ?? []).map((d, i) => (
                              <tr key={i}>
                                <td>{d.law}</td>
                                <td>
                                  <span className={`tag ${d.issue === "non_official_source" ? "NEW" : "KNOWN"}`}>
                                    {d.issue === "non_official_source" ? "non-official source" : "missing URL"}
                                  </span>
                                </td>
                                <td>
                                  {d.baseline_url ? (
                                    <a href={d.baseline_url} target="_blank" rel="noreferrer">
                                      {d.baseline_host}
                                    </a>
                                  ) : (
                                    "—"
                                  )}
                                </td>
                                <td className="snippet">{d.detail}</td>
                                <td>
                                  {d.suggested_official_source ? (
                                    <a href={d.suggested_official_source} target="_blank" rel="noreferrer">
                                      {d.suggested_official_source.replace(/^https?:\/\//, "")}
                                    </a>
                                  ) : (
                                    "—"
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}
                </section>
              )}

              {/* ===== Sources ===== */}
              {tab === "sources" && (
                <section className="tabpanel" role="tabpanel">
                  {discover.sources.length === 0 && (result?.sources.length ?? 0) === 0 ? (
                    <div className="empty-note">
                      {paste ? "Raw-provision mode skips discovery — no sources are crawled." : "Discovered sources appear here as the crawl runs."}
                    </div>
                  ) : (
                    <>
                      <div className="panel">
                        <h2>
                          <span className="num">1</span> Discovered sources{" "}
                          <span className="hint">seed + crawl + reference-chase, gated to authoritative gov sources</span>
                        </h2>
                        <div className="sources">
                          {(discover.sources.length ? discover.sources : result?.sources ?? []).map((s, i) => (
                            <SourceCard key={i} s={s} info={fetchInfo[s.url]} />
                          ))}
                        </div>
                      </div>
                      {discover.documents.length > 0 && (
                        <div className="panel">
                          <h2>
                            <span className="num">2</span> Extracted documents{" "}
                            <span className="hint">fetch → type-route (HTML / PDF / OCR) → chunk at article boundaries</span>
                          </h2>
                          <ul className="doc-list">
                            {discover.documents.map((d, i) => (
                              <li className="doc" key={i}>
                                <span className={`pill doc-type ${d.doc_type}`}>{DOC_TYPE_LABEL[d.doc_type] ?? d.doc_type}</span>
                                <SourceLink url={d.source_url}>{d.title}</SourceLink>
                                {d.page_count != null && d.doc_type !== "html" && (
                                  <span className="doc-meta">
                                    {d.page_count} page{d.page_count === 1 ? "" : "s"}
                                  </span>
                                )}
                                {d.doc_type === "pdf_scanned" && d.ocr_cer != null && <CerBadge cer={d.ocr_cer} />}
                                {d.served_via && (
                                  <span className={`pill served ${d.served_via === "bundled_fallback" ? "warn" : ""}`} title="how the document was fetched">
                                    {SERVED_LABEL[d.served_via] ?? d.served_via}
                                  </span>
                                )}
                                {d.doc_type === "pdf_scanned" && (
                                  <button className="ghost-sm" onClick={() => setOcrDoc(d)}>
                                    See the OCR ↗
                                  </button>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {skipped.length > 0 && (
                        <details className="skipped">
                          <summary>
                            {skipped.length} source{skipped.length === 1 ? "" : "s"} fetched/judged but not mapped
                            (quarantined or fetch/extract failed — handled, not silently dropped)
                          </summary>
                          <ul>
                            {skipped.map((s, i) => (
                              <li key={i}>
                                <span className="muted">{s.url}</span> — {s.reason}
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}
                    </>
                  )}
                </section>
              )}

              {/* ===== RDTII Score ===== */}
              {tab === "score" && (
                <section className="tabpanel" role="tabpanel">
                  {!result ? (
                    <div className="empty-note">The RDTII score breakdown appears once the run completes.</div>
                  ) : (
                    <>
                      {result.pillar_score ? (
                        <ScoreBreakdown score={result.pillar_score} />
                      ) : (
                        <div className="empty-note">No Zone-3 score was produced for this run.</div>
                      )}
                      {recallPct !== null && missingCodes.length > 0 && (
                        <div className="muted small coverage-missing">
                          Gold indicators for Pillar {result.pillar} with no provision yet:{" "}
                          <b>{missingCodes.join(", ")}</b> — the remaining recall gap (the live full-Act crawl
                          closes more of it).
                        </div>
                      )}
                      <details className="legend">
                        <summary>What do the labels mean?</summary>
                        <ul>
                          <li>
                            <span className="tag NEW">NEW</span> a clause ARDEA found <b>beyond</b> the official
                            sample database (these earn the most points) ·{" "}
                            <span className="tag KNOWN">KNOWN</span> already in the database.
                          </li>
                          <li>
                            <span className="pill ok">Authoritative</span> an official government source ·{" "}
                            <span className="pill bad">Quarantined</span> a non-government link, blocked
                            before it’s even read.
                          </li>
                          <li>
                            how each source was found: <span className="via via-seed">seed</span> a starting URL
                            · <span className="via via-crawl">portal-crawl</span> followed a link ·{" "}
                            <span className="via via-reference_chase">reference-chase</span> followed a citation
                            inside one law to another law.
                          </li>
                          <li>
                            <span className="pill st st-review">review</span> /{" "}
                            <span className="pill st st-auto_accept">auto-accept</span> = how confident the
                            match is. Either way, <b>every quote is verbatim-checked against the source</b>; a
                            paraphrase is rejected.
                          </li>
                        </ul>
                      </details>
                    </>
                  )}
                </section>
              )}
            </div>
          </>
        )}
      </main>

      {audit &&
        (audit.source_url.endsWith(".pdf") ? (
          <PdfAuditView
            url={audit.source_url}
            snippet={audit.verbatim_snippet}
            pageHint={pageOf(audit.location_reference)}
            title={`${audit.law_name} · ${audit.article_section}`}
            onClose={() => setAudit(null)}
          />
        ) : (
          <HtmlAuditView
            url={audit.source_url}
            snippet={audit.verbatim_snippet}
            locationReference={audit.location_reference}
            title={`${audit.law_name} · ${audit.article_section}`}
            onClose={() => setAudit(null)}
          />
        ))}

      {ocrDoc && <OcrView doc={ocrDoc} rows={result?.rows ?? []} onClose={() => setOcrDoc(null)} />}
    </div>
  );
}
