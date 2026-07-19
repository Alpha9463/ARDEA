# ARDEA — Stage 2 Demo — 10-min LIVE recorded presentation

The full live stack: SearXNG metasearch → Playwright crawl → OCR → Claude → verified rows.
Record silent (screen), then add voiceover; edit the ~5-min live crawl down to a few seconds.
Verified live numbers (SG · Pillar 6): rows=17 · new_evidence=14 · sources=41
(28 discovered via SearXNG) · cost=$0.0649 · model=claude-haiku-4-5-20251001.

## Before recording (off camera)
- Engine up: `colima start` (VM), SearXNG container auto-restarts — confirm with
  `curl -sSf http://localhost:8888 >/dev/null && echo up`.
- `.env` is already on the live stack: ARDEA_LLM=anthropic, ARDEA_CRAWLER=playwright,
  ARDEA_SEARCH=searxng. For a clean on-camera command AND honest (uncached) cost, add
  these two lines to `.env` so every run is fresh:
      ARDEA_CACHE_TTL_S=0
      ARDEA_LLM_CACHE_TTL_S=0
  Then the on-camera command is simply:  .venv/bin/python run.py --country SG --pillar 6
- Do-Not-Disturb ON, terminal ~18-22pt, 1080p. Open ready: terminal in repo root,
  data/outputs/SG_P6/SG_P6.csv, data/fixtures/sg_pdpa_transfer_scanned.pdf, browser for UI.
- Audit UI: run `make api` (:8000) and `make ui` (:5173) beforehand so the tab is live.
- RECORDING THE LIVE RUN: the crawl takes ~5 min. Start the command on camera, then in
  edit either speed-ramp the crawl to ~10-15 s or hard-cut from "command entered" to the
  finished result. Row counts vary slightly per run (metasearch is non-deterministic).

--------------------------------------------------------------------------------
1 · 0:00–0:45 — INTRO
--------------------------------------------------------------------------------
RECORD: Title card or README.md open.
SAY: "This is ARDEA — a self-hostable AI pipeline for the ESCAP RDTII workflow. You give
it a single country name; it returns article-level, citation-verified mappings for Pillar 6,
cross-border data, and Pillar 7, domestic data. Its core principle: anti-hallucination is
enforced by architecture, not by prompting — every exported row is a verbatim quote
relocated in its source document, or it is not exported at all. And everything you're about
to see is running live — real search, real crawl, a real language model."

--------------------------------------------------------------------------------
2 · 0:45–2:15 — THE LIVE COMMAND  (edit-compress the crawl)
--------------------------------------------------------------------------------
RECORD: Type and run  .venv/bin/python run.py --country SG --pillar 6
        Let the live log scroll briefly (SearXNG queries, portals crawled), then
        edit-compress to the final result:
  ✓ SG · Pillar 6 · model=claude-haiku-4-5-20251001+ocr:tesseract+tax:guide
    rows=17  new_evidence=14  sources=41  cost=$0.0649  (~5 min)
SAY: "One command, one input — the country. Watch what happens: ARDEA queries a self-hosted
SearXNG metasearch engine, discovers government portals on its own, crawls them live,
OCRs the documents, and maps provisions with Claude. No predefined URL list. It comes back
with seventeen citation-verified rows from forty-one live sources, and it tells you exactly
what it cost — about six cents. That cost transparency is deliberate; the rubric rewards it."

--------------------------------------------------------------------------------
3 · 2:15–3:45 — AUTONOMOUS DISCOVERY (the headline claim, proven)
--------------------------------------------------------------------------------
RECORD: cat data/outputs/SG_P6/discovery_log.json — scroll; point at entries whose
        "discovered_via" is "searxng", then "crawl", "reference_chase", and a
        "quarantined" non-government domain.
SAY: "Here's the proof it discovered these itself. Twenty-eight of these sources were found
live via SearXNG metasearch — not from any list we gave it. Others were reached by crawling
links, and some by chasing legal cross-references out of the statute text into subsidiary
regulations. Meanwhile the authority gate quarantines any non-government domain before we
ever fetch it — you can see one flagged right here. Binding primary law is mapped; guidance
is kept as context but never cited as authority."

--------------------------------------------------------------------------------
4 · 3:45–5:00 — THE CSV (policy-judge artifact)
--------------------------------------------------------------------------------
RECORD: Open SG_P6.csv. Scroll slowly. Hover a Verbatim Snippet cell; point at the
        Discovery Tag column (KNOWN vs NEW) and the Notes column.
SAY: "This is the policy-judge artifact — the official thirteen-column submission template,
reviewable row by row. The verbatim-snippet cell is copied character-for-character from the
source law; every one is guaranteed to string-match its source, or it's never exported.
Rows are tagged KNOWN if they're already in the official Round-1 database, or NEW if ARDEA
surfaced them independently — and fourteen of these seventeen are NEW."

--------------------------------------------------------------------------------
5 · 5:00–7:00 — CENTERPIECE: scanned PDF → OCR → citation
--------------------------------------------------------------------------------
RECORD (a): Open data/fixtures/sg_pdpa_transfer_scanned.pdf — show it's an image, no
            selectable text.
SAY (a): "Some government sources are image-only scanned print copies. Here's Singapore's
Transfer Regulations as a pure scan — no text layer. ARDEA OCRs it automatically."
RECORD (b): Show the discovery_log entry for the scanned Transfer-Regs PDF (its OCR
            error-rate, below the review gate); then the Transfer-Regs rows in the CSV.
SAY (b): "It was OCR'd, its error rate checked against a threshold, and it produced these
Transfer-Regulations rows — reached by following a citation out of the main Act."
RECORD (c): In a Python REPL:
  from ardea.domain.verification import verify_excerpt
  src = "An organisation shall not transfer any personal data to a country or territory outside Singapore except in accordance with requirements prescribed under this Act."
  verify_excerpt("shall not transfer any personal data", src).ok             # True
  verify_excerpt("organisations are not allowed to send data abroad", src).ok # False
  verify_excerpt("shall transfer any personal data", src).ok                 # False
SAY (c): "And here's the anti-hallucination guarantee, live. An exact quote passes. A
paraphrase is rejected. And the classic OCR distortion — 'shall NOT transfer' misread as
'shall transfer' — is rejected too. This is a deterministic string match, no model involved.
A prompt that says 'quote exactly' is a hope; this is a guarantee. On failure the mapping is
dropped and never exported."

--------------------------------------------------------------------------------
6 · 7:00–8:00 — NEW EVIDENCE + COST
--------------------------------------------------------------------------------
RECORD: cat data/outputs/SG_P6/cost_estimate.json (real input/output tokens, usd).
SAY: "Fourteen NEW provisions beyond the official database — and NEW evidence is worth
twenty of the forty substantive-accuracy points. And every token is accounted for: real
usage, real dollars, about six cents for this whole live run. Accuracy and cost-efficiency,
both measured."

--------------------------------------------------------------------------------
7 · 8:00–8:45 — MODULARITY (15 points)
--------------------------------------------------------------------------------
RECORD: Run  .venv/bin/python run.py --country SG --pillar 6 --taxonomy template
        (fast if cached), then open src/ardea/container.py.
SAY: "The whole backend is modular. The taxonomy, the language model, the OCR engine, the
crawler, and the search layer are each swappable by one environment variable — no code
change. Commercial Claude to self-hosted open weights is ARDEA_LLM=ollama. The composition
root is the only place that selects an implementation. The rubric awards fifteen points for
exactly this, and judges test it."

--------------------------------------------------------------------------------
8 · 8:45–9:30 — AUDIT UI
--------------------------------------------------------------------------------
RECORD: Browser at http://localhost:5173. Click a row's "verify ↗" — the PDF.js
        side-by-side opens the source, jumps to the cited page, highlights the snippet.
SAY: "And it's auditable by a human. One click from any mapping opens the source document at
the exact page, with the cited clause highlighted over the original text. Auditability made
literal — a policy reviewer can verify every row in seconds."

--------------------------------------------------------------------------------
9 · 9:30–10:00 — CLOSE
--------------------------------------------------------------------------------
RECORD: Back to the terminal showing the live result, or the title card.
SAY: "To recap: a single country name in; live autonomous discovery via SearXNG; scanned
documents OCR'd and every citation verified against its source; fourteen NEW provisions
surfaced beyond the official database; a fully modular, self-hostable, auditable stack — for
about six cents a run. That's ARDEA."
