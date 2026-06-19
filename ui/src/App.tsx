import { useState } from "react";
import { runPipeline } from "./api";
import { PdfAuditView } from "./PdfAuditView";
import type { OutputRow, PipelineResult } from "./types";

const COUNTRIES = ["SG", "AU", "MY"];

// "page 12" -> 12; anything else -> 0 (unknown).
function pageOf(locationReference: string): number {
  const m = /page\s+(\d+)/i.exec(locationReference);
  return m ? Number(m[1]) : 0;
}

export function App() {
  const [country, setCountry] = useState("SG");
  const [pillar, setPillar] = useState(6);
  const [audit, setAudit] = useState<OutputRow | null>(null);
  const [result, setResult] = useState<PipelineResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onRun() {
    setLoading(true);
    setError(null);
    try {
      setResult(await runPipeline(country, pillar));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app">
      <header>
        <h1>ARDEA · Audit UI</h1>
        <p className="sub">Citation-verified RDTII Pillar 6/7 evidence — every row is auditable.</p>
      </header>

      <div className="controls">
        <select value={country} onChange={(e) => setCountry(e.target.value)}>
          {COUNTRIES.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
        <select value={pillar} onChange={(e) => setPillar(Number(e.target.value))}>
          <option value={6}>Pillar 6 — Cross-border data</option>
          <option value={7}>Pillar 7 — Domestic data protection</option>
        </select>
        <button onClick={onRun} disabled={loading}>
          {loading ? "Running…" : "Run engine"}
        </button>
      </div>

      {error && <div className="error">{error}</div>}

      {result && (
        <>
          <div className="summary">
            <span><strong>{result.rows.length}</strong> provisions</span>
            <span><strong>{result.rows.filter((r) => r.discovery_tag === "NEW").length}</strong> NEW</span>
            <span><strong>{result.sources.length}</strong> sources</span>
            <span>model: <code>{result.cost.model_version}</code></span>
          </div>
          <table>
            <thead>
              <tr>
                <th>Indicator</th><th>Article</th><th>Tag</th>
                <th>Verbatim snippet</th><th>Rationale</th><th>Conf.</th><th>Audit</th>
              </tr>
            </thead>
            <tbody>
              {result.rows.map((r, i) => (
                <tr key={i}>
                  <td><code>{r.indicator_id}</code></td>
                  <td>{r.article_section}</td>
                  <td><span className={`tag ${r.discovery_tag}`}>{r.discovery_tag}</span></td>
                  <td className="snippet">“{r.verbatim_snippet}”</td>
                  <td>{r.mapping_rationale}</td>
                  <td>{r.confidence?.toFixed(2) ?? "—"}</td>
                  <td>
                    <button className="link-btn" onClick={() => setAudit(r)}>
                      verify ↗
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      {audit && (
        <PdfAuditView
          url={audit.source_url}
          snippet={audit.verbatim_snippet}
          pageHint={pageOf(audit.location_reference)}
          title={`${audit.law_name} · ${audit.article_section}`}
          onClose={() => setAudit(null)}
        />
      )}
    </div>
  );
}
