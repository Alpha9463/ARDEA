# UI review — edge cases, fixes, and remaining suggestions

_Reviewed 2026-07-03 against `main` @ `1eeb98b` (all 3.5k lines of `ui/src`), with
edge-case micro-tests run against verbatim copies of the pure functions, **plus a live
browser walkthrough** on the running dev stack (SG·P6 run, row detail, HTML audit,
scanned-PDF OCR view, PDF audit, baseline tab, invalid-economy input, Esc handling).
`tsc --noEmit` clean before and after the fixes below._

## Live-verified ✅

SG·P6 offline run (9 rows / 5 NEW / 2.7s / $0.0000) · HTML audit view focuses the
anchored section and highlights the verbatim clause · OCR drawer renders the scanned
page image next to the recovered text with citations highlighted (CER 0.15% badge) ·
**PdfAuditView now renders the scanned PDF inline through the `/api/source` proxy
(fix #1 verified live — previously a guaranteed offline CORS failure)** · Esc closes
drawers (fix #4 verified) · baseline tab shows 10 SG findings with official-source
suggestions · Last-Amended backfill (#119) visible in row detail ("February 2021") ·
invalid economy now shows the actionable message (see fix #6) · absence-row audit
opens the cited general law without crashing.

## What was tested

Pure-logic edge cases (all pass): CSV serialisation (BOM present, quote doubling,
newlines-in-quotes legal), `pageOf` locator parsing (`page N` ✓, anchors/`p. 3`/empty → 0,
safe fallback), `scoreTier` boundaries (0 / 0.25 / 0.5 / 0.75 / 1 — the 0.25 DPIA level
renders amber, no unstyled chip), `modelProvenance` (empty/malformed strings safe),
OCR `segment` highlighting (overlapping, nested, repeated, empty snippets — always
lossless), PDF `matchingItems` (cross-item matches, whitespace/case-insensitive),
`findSnippetPage` hint ordering (out-of-range hints filtered), and the recall KPI's
exclusion of `absence-synthesis` rows (absence rows cannot inflate recall — matches
`eval/run.py`).

The run-superseding logic (`runGenRef` + AbortController) is correctly threaded through
every async continuation (stream events, `finishReveal`, `getGold`, load-run) — no
stale-run bleed found. UI `OFFICIAL_COLS` / `EXTENDED_COLS` match the backend's
`OFFICIAL_COLUMNS` / `OUTPUT_COLUMNS` exactly. Tab keyboard nav (arrow keys), filter
index resets, and the SSE error paths are sound.

## Fixes applied (in this working tree — review, gate, PR)

1. **PdfAuditView now loads PDFs through the manifest-gated `/api/source` proxy**
   (with raw-URL fallback), matching OcrView/HtmlAuditView. Before, it fetched the raw
   gov URL — guaranteed CORS failure offline, i.e. the click-to-source beat for *native*
   PDFs fell back to a link instead of the highlighted page. **Re-test the SG P6 →
   verify ↗ flow on a PDF row before recording.**
2. **React error boundary** (`main.tsx`) — a render crash (e.g. a hand-trimmed run JSON)
   now shows a recoverable message instead of a white screen mid-demo.
3. **`onLoadRun` tolerates partial exports** — missing `verified` / `sources` / `cost`
   are defaulted instead of crashing the KPI row.
4. **Escape closes the audit/OCR drawers** (topmost first).
5. **Stale empty-state copy fixed** — claimed offline fixtures for "SG, AU and MY";
   the corpus now covers all 11 economies.
6. **Actionable stream-failure message** — an unrecognised economy (or dead backend)
   said only "stream connection failed" (EventSource can't read the 422); it now says
   to check the economy name and that the API server is running. Verified live.
7. **Gold-recall KPI now matches `make eval` exactly** — the UI counted only mined
   rows, so SG·P6 showed **3/4 (75%)** while the committed eval measures **100%**: a
   contradiction a judge would spot. `/api/gold` now also returns `absence_codes`
   (gold codes whose finding is a genuine, polarity-aware absence — computed by the
   same `eval/run.py` helper), and the UI credits a synthesized absence row only for
   those codes. Absence rows still can't inflate recall for gold-present indicators.
   Old servers/exports lacking the field degrade to the previous strict count.
   **Requires an API server restart to take effect, and the full Python gate before
   the PR (`ruff … && mypy src && pytest -m "not live"`).**
8. **Absence-row audit drawers** — showed an empty `“”` quote; now labelled
   "Absence row — no provision to quote; the cited general law is shown below."

## Known limits (documented, deliberate — fine for Round 1)

- `matchingItems` can miss a snippet that *straddles* one abnormally long text item
  (>60-char overshoot heuristic); the page still renders, only the yellow box is lost.
- Nested equal-start highlight ranges keep the shorter match (cosmetic).
- CSV cells are not neutralised against Excel formula injection (`=…`). Deliberate:
  the official submission must carry verbatim text; noted in case a judge asks.
- `segment()` in OcrView matches rows to scans via scalar `source_url` only — a row
  whose *secondary* URL is the scan won't highlight (rare; multi-URL consolidation).

## Remaining suggestions, prioritized

**P0 — before the recording**
- Restart the API server so fix #7 serves `absence_codes`, then re-run SG·P6 and
  confirm the gold-recall KPI reads **4/4 (100%)**, matching `docs/eval-results.md`.
- Run the full Python gate (fix #7 touches `src/ardea/api/app.py`).
- Smoke the load-run JSON replay once (the only flow not exercised live).

**P1 — high value, small**
- Drawers lack `role="dialog"` + `aria-modal` + focus trap; add for a11y polish.
- When a stream dies, the error is a generic "stream connection failed" — surface the
  last SSE `error` detail (backend already emits it) so a live-demo hiccup reads as
  diagnosable, not mysterious.
- The `no result + no error` stream end silently resets to idle (`stage(-1)`); show a
  one-line "run produced no result — retry" note.

**P2 — nice for the finale**
- Row-filter for REVIEW/CONFLICT/REJECTED verified statuses (the queues exist in data;
  a judge asking "show me the rejected one" is a great moment).
- Virtualize/paginate the provisions table if a live run ever exceeds ~200 rows.
- Deduplicate the doc-list markup between Pipeline and Sources tabs (maintenance only).
