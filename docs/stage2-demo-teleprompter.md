# ARDEA — Stage 2 Demo — Teleprompter & Run-Sheet (10 min)

Read the **SAY** blocks aloud (voiceover pass). Do the **SHOW / RUN** actions on screen
(silent screen-capture pass). Method: record the screen silently, add voiceover after,
then compress the ~4.5-min live crawl in §2 to ~10–15 s.

**Legend:** 🎙️ = read aloud · 🎥 = have this on screen / do this · ⌨️ = type this exact command

**Baselined against a real live run (SG · Pillar 6, Gemini, 2026-07-20, post country-gate fix):**
`rows=14 · new_evidence=11 · sources=46 · cost=$0.0021 · 109.46s`
`model=gemini-2.5-flash+ocr:tesseract+tax:guide` · discovery: **searxng 28**, seed 7, crawl 7, reference_chase 3, bundled 1.
Authority: **40 authoritative, 6 quarantined**. Every exported row cites only `sso.agc.gov.sg`
or `www.mti.gov.sg` — zero foreign domains.
Row counts vary per run (metasearch is non-deterministic) — narrate the number you actually get.

---

## ✅ FIXED SINCE THE LAST DRAFT — §3 is now your strongest section

The previous draft flagged two blocking problems. Both are **fixed in code**, verified by a
live run:

**1. The authority gate now filters by target country.** `AuthorityGate.judge()` accepted any
government TLD regardless of the economy being mapped, so `.gov` / `.gov.au` / `.gov.ph`
passed on an SG run. `src/ardea/adapters/authority.py` now scopes the suffix list to the
target's ccTLD, and quarantines governmental-but-foreign hosts under a distinct reason.
This was a real latent bug — curated seeds hid it until live SearXNG was switched on.

**2. The four off-topic foreign sources are now quarantined, not cited.** This run caught
**six**, all via SearXNG, all correctly rejected:
`pmc.ncbi.nlm.nih.gov`, `www.fsis.usda.gov`, `travel.state.gov`, `www.dfat.gov.au`,
`www.state.gov`, `pidswebs.pids.gov.ph` — each logged as
`foreign_government_domain:<host>`.

**This turns §3 from a liability into the headline.** You can now scroll the discovery log on
camera freely, and the quarantine claim is *true* with real examples — a live-caught bad hit,
not the planted `notgov-example.com` fixture the old committed proof relied on.

**Also note (`docs/live-proof` is NOT comparable):** the committed proof ran on the
`seed`+`fixture` stack — 15 sources, **zero via SearXNG**, and its one "quarantine" was the
synthetic `notgov-example.com`. Its numbers were never from a live metasearch run, so don't
cite them alongside these.

### Two claims still NOT supported — do not say these

- **"Reached by following a citation out of the Act into a subsidiary regulation."** The three
  `reference_chase` entries are all `sso.agc.gov.sg/Browse/...` **portal index pages**, not a
  statute→subsidiary cross-reference. The scanned Transfer-Regs PDF is `discovered_via:
  "bundled"`. Say "reached by following links out of the statute portal" instead.
- **OCR error rate is not in `discovery_log.json`.** It *is* real — `ocr_quality_cer = 0.0015`
  (0.15%) — but it lives in **`SG_P6.json`** only; neither CSV carries it. §5(b) below points
  at the right file.

---

## PRE-FLIGHT — off camera (before you hit record)

**Terminals:** T1 = recording terminal (repo root) · T2 = API server · T3 = UI dev server.

1. ⌨️ Docker VM + SearXNG: `docker compose -f infra/docker-compose.yml up -d searxng`
2. ⌨️ Confirm: `curl -sSf http://localhost:8888 >/dev/null && echo up`
3. 🎥 `.env` should read: `ARDEA_LLM=gemini`, `ARDEA_CRAWLER=playwright`, `ARDEA_SEARCH=searxng`,
   plus `ARDEA_CACHE_TTL_S=0` and `ARDEA_LLM_CACHE_TTL_S=0` (fresh run = honest cost).
   ⚠️ Those two TTL lines make `tests/unit/test_no_cache_toggle.py` fail — expected; revert after recording.
4. ⌨️ **T2**: `make api`  → http://localhost:8000
5. ⌨️ **T3**: `make ui`   → http://localhost:5173
6. ⌨️ **T1** dry run (also generates the files §3/§4/§6 open):
   `.venv/bin/python run.py --country SG --pillar 6`
7. 🎥 Do-Not-Disturb ON, terminal 18–22 pt, 1920×1080, clean menu bar.
8. 🎥 Pre-open: `data/outputs/SG_P6/SG_P6.csv`, `discovery_log.json`, `cost_estimate.json`,
   `data/fixtures/sg_pdpa_transfer_scanned.pdf`, browser at `localhost:5173`.

---

## 1 · 0:00–0:45 — INTRO

🎥 SHOW: Title card, or `README.md` open.

🎙️ SAY:
> "This is ARDEA — a self-hostable AI pipeline for the ESCAP RDTII workflow. You give it a single country name; it returns article-level, citation-verified mappings for Pillar 6, cross-border data, and Pillar 7, domestic data. Its core principle: anti-hallucination is enforced by architecture, not by prompting — every exported row is a verbatim quote relocated in its source document, or it is not exported at all. And everything you're about to see is running live — real search, real crawl, a real language model."

---

## 2 · 0:45–2:15 — THE LIVE COMMAND  (edit-compress the crawl afterward)

🎥 SHOW: T1 at repo root. Type and run it; let the log scroll a few seconds.

⌨️ RUN: `.venv/bin/python run.py --country SG --pillar 6`

🎥 Crawl takes ~2 min — stop capture once it's clearly running, then speed-ramp to ~10–15 s
or hard-cut to the result:
```
✓ SG · Pillar 6 · model=gemini-2.5-flash+ocr:tesseract+tax:guide
  rows=14  new_evidence=11  sources=46  cost=$0.0021  (109.46s)
```

🎙️ SAY:
> "One command, one input — the country. Watch what happens: ARDEA queries a self-hosted SearXNG metasearch engine, discovers government portals on its own, crawls them live, OCRs the documents, and maps provisions with Gemini. No predefined URL list. It comes back with fourteen citation-verified rows drawn from forty-six live sources, and it tells you exactly what it cost — a fifth of a cent. That cost transparency is deliberate; the rubric rewards it."

---

## 3 · 2:15–3:45 — AUTONOMOUS DISCOVERY (the headline claim, proven)

🎥 SHOW: the discovery log. Point at entries whose `"discovered_via"` is `"searxng"`, then
`"crawl"`. **Then scroll to a `"quarantined"` entry** and rest on the
`"foreign_government_domain:..."` reason — this is the money shot. Safe to scroll freely now.

⌨️ RUN: `cat data/outputs/SG_P6/discovery_log.json`

Optional, if you want the quarantines isolated on screen instead of scrolling:
⌨️ RUN: `grep -A1 quarantined data/outputs/SG_P6/discovery_log.json | head -30`

🎙️ SAY:
> "Here's the proof it discovered these itself. Twenty-eight of these forty-six sources were found live via SearXNG metasearch — not from any list we gave it. Others were reached by following links out of the statute portal. And every source passes an authority gate before it can be cited. Watch this one: the metasearch returned a US National Institutes of Health page, and an Australian trade document. Both are genuine government domains — but they are not Singapore's government. The gate quarantines them as foreign-jurisdiction, with the reason recorded right here. Six were caught this run. That check is jurisdictional, not just 'is this a dot-gov'. Every source carries its provenance in the log — how it was found, and whether it's binding primary law or merely guidance. Binding primary law is mapped; guidance is kept as context but never cited as authority."

---

## 4 · 3:45–5:00 — THE CSV (policy-judge artifact)

🎥 SHOW: open `SG_P6.csv`. Scroll slowly. Hover a **Verbatim Snippet** cell; point at the
**Discovery Tag** column (KNOWN vs NEW) and the **Notes** column.

⌨️ OPEN: `data/outputs/SG_P6/SG_P6.csv`

🎙️ SAY:
> "This is the policy-judge artifact — the official thirteen-column submission template, reviewable row by row. The verbatim-snippet cell is copied character-for-character from the source law; every one is guaranteed to string-match its source, or it's never exported. Rows are tagged KNOWN if they're already in the official Round-1 database, or NEW if ARDEA surfaced them independently — and eleven of these fourteen are NEW."

---

## 5 · 5:00–7:00 — CENTERPIECE: scanned PDF → OCR → citation

**(a)**
🎥 SHOW: open `data/fixtures/sg_pdpa_transfer_scanned.pdf` — try to select text; you can't.

🎙️ SAY (a):
> "Some government sources are image-only scanned print copies. Here's Singapore's Transfer Regulations as a pure scan — no text layer. ARDEA OCRs it automatically."

**(b)**
🎥 SHOW: the discovery-log entry for `sso.agc.gov.sg/SL/PDPA-TransferRegs-2021.pdf` — point at
`"kind": "scanned_print_copy"` and `"binding": "binding"`. Then the Transfer-Regs rows in the CSV.
🎥 THEN show the measured OCR accuracy — it is in **`SG_P6.json`**, not the CSV or discovery log:

⌨️ RUN: `grep -B4 ocr_quality_cer data/outputs/SG_P6/SG_P6.json | head -20`

🎙️ SAY (b):
> "The log flags it as a scanned print copy from the Attorney-General's own repository, binding primary law. It was OCR'd with Tesseract at a measured character error rate of fifteen hundredths of one percent — and it produced these Transfer-Regulations rows. That's text that exists nowhere as machine-readable data."

**(c)**
🎥 SHOW: T1 — Python REPL, run these four lines live.

⌨️ RUN: `.venv/bin/python`
```python
from ardea.domain.verification import verify_excerpt
src = "An organisation shall not transfer any personal data to a country or territory outside Singapore except in accordance with requirements prescribed under this Act."
verify_excerpt("shall not transfer any personal data", src).ok              # True
verify_excerpt("organisations are not allowed to send data abroad", src).ok # False
verify_excerpt("shall transfer any personal data", src).ok                  # False
```

🎙️ SAY (c):
> "And here's the anti-hallucination guarantee, live. An exact quote passes. A paraphrase is rejected. And the classic OCR distortion — 'shall NOT transfer' misread as 'shall transfer' — is rejected too. This is a deterministic string match, no model involved. A prompt that says 'quote exactly' is a hope; this is a guarantee. On failure the mapping is dropped and never exported."

---

## 6 · 7:00–8:00 — NEW EVIDENCE + COST

🎥 SHOW: the cost estimate (real input/output tokens, USD).

⌨️ RUN: `cat data/outputs/SG_P6/cost_estimate.json`

🎙️ SAY:
> "Eleven NEW provisions beyond the official database — and NEW evidence is worth twenty of the forty substantive-accuracy points. And every token is accounted for: real usage, real dollars — a fifth of a cent for this entire live run. Accuracy and cost-efficiency, both measured."

---

## 7 · 8:00–8:45 — MODULARITY (15 points)

🎥 SHOW: run the taxonomy swap, then open the composition root.

⌨️ RUN: `.venv/bin/python run.py --country SG --pillar 6 --taxonomy template`
⌨️ THEN OPEN: `src/ardea/container.py`
⚠️ With cache TTLs at 0 this re-runs the full crawl (~2 min) — either speed-cut it like §2, or
temporarily raise the TTLs for this take.

🎙️ SAY:
> "The whole backend is modular. The taxonomy, the language model, the OCR engine, the crawler, and the search layer are each swappable by one environment variable — no code change. Commercial Gemini to self-hosted open weights is ARDEA_LLM=ollama. The composition root is the only place that selects an implementation. The rubric awards fifteen points for exactly this, and judges test it."

---

## 8 · 8:45–9:30 — AUDIT UI

🎥 SHOW: browser at http://localhost:5173. Click a row's **"verify ↗"** — PDF.js opens the
source side-by-side, jumps to the cited page, highlights the snippet.

🎙️ SAY:
> "And it's auditable by a human. One click from any mapping opens the source document at the exact page, with the cited clause highlighted over the original text. Auditability made literal — a policy reviewer can verify every row in seconds."

---

## 9 · 9:30–10:00 — CLOSE

🎥 SHOW: back to T1 showing the live result, or the title card.

🎙️ SAY:
> "To recap: a single country name in; live autonomous discovery via SearXNG, with a jurisdictional authority gate that rejects even genuine government sources from the wrong country; scanned documents OCR'd and every citation verified against its source; eleven NEW provisions surfaced beyond the official database; a fully modular, self-hostable, auditable stack — for a fifth of a cent a run. That's ARDEA."

---

## TEARDOWN

- ⌨️ Ctrl-C in T2 and T3; `make down` to stop infra.
- ⌨️ Revert the recording-only cache lines in `.env` (`ARDEA_CACHE_TTL_S`, `ARDEA_LLM_CACHE_TTL_S`)
  so `tests/unit/test_no_cache_toggle.py` passes again.
