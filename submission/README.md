# Submission artifacts — Deliverable 2 (structured output)

`outputs/` holds the complete structured-output set for **every covered economy ×
both pillars** (22 slices): Round 1 (Singapore, Australia, Malaysia) + the final
round (Thailand, China, India, Indonesia, Russian Federation, Lao PDR, Mongolia)
+ **Timor-Leste**, the 20-point bonus economy.

Each `<CC>_P<n>/` folder contains:

| File | What |
|---|---|
| `<CC>_P<n>.csv` | **Official 13-column submission CSV** — exact template columns, UN economy names, single direct source URLs, UTF-8 BOM (Excel-safe), validated by `eval/assert_schema.py` |
| `<CC>_P<n>_extended.csv` | 20-column technical view (+ Pillar, Coverage, Sector, Relevance, RDTII Score, flags, cited absence rows) |
| `<CC>_P<n>.json` | Full run record: provisions with verbatim spans, calibrated confidence, scores, baseline discrepancies |
| `discovery_log.json` | Every source seen and how the authority gate judged it |
| `<CC>_baseline_discrepancies.csv` | Error-checking findings against the organisers' Round-1 inventory (where present) |
| `cost_estimate.json` | Token + USD accounting for the run |

Regenerate everything from source with one command (offline, zero keys, ~2 min):

```bash
make package
```

Notes for reviewers:
- Every `Verbatim Snippet` is **string-match verified** against its source before
  export — an unverifiable citation is rejected, never shipped.
- `TL_P6.csv` is deliberately **header-only**: Timor-Leste has no qualifying
  Pillar-6 provisions (no comprehensive data-transfer regime exists), and the
  template is "one row per provision". The cited absence rows — naming the
  constitutional guarantee as the governing norm — are in `TL_P6_extended.csv`.
- These are the deterministic offline-profile outputs — the CSV content is
  reproducible bit-for-bit; the JSON/log sidecars carry per-run metadata
  (timestamps, timings) that varies between runs.
  Live-LLM runs (real Gemini, self-hosted Qwen) are committed separately under
  [`docs/live-proof/`](../docs/live-proof/); measured accuracy vs the organiser
  gold is in [`docs/eval-results.md`](../docs/eval-results.md).
