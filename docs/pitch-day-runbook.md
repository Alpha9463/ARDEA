# Live Pitch Runbook — Monday 3 August 2026

Team #73 ARDEA · slot **14:15–14:30 Bangkok (ICT)** = **17:15–17:30 AEST**.
Join the Zoom waiting room by **13:55 ICT / 16:55 AEST**. Keep **17:00–20:00 AEST**
free: the room runs 14:00–17:00 ICT and contingency slots go to the end of the
schedule.

The live pitch is **50 % of the final score** (the 20 July submission is the
other 50 %). Results announced 5 August. Do not contact judges or the
secretariat before then.

## Session format (fixed, never extended)

| Segment | Length | Marks |
| --- | --- | --- |
| Presentation (we drive) | 8 min | warning at 7:00, **hard mute at 8:00** |
| Q&A (judge-led) | 7 min | warning at 6:00, removed at 7:00 |

- Closed session, English, cameras **on for every member, the whole time**.
- Begin presenting **immediately** on entering the Judges Room — deck must
  already be open and one click from screen share.
- All members must join; only some need to speak. No need to declare roles.

## Staged and running before joining (13:40 ICT)

- [ ] `make api` and `make ui` running; http://localhost:5173 open and warm
      (first Vite load is slow — click through every tab once).
- [ ] `.env` loaded with the Gemini key; a terminal ready with the repo venv
      (`.venv/bin/python`, never `uv run`).
- [ ] **Cache pre-warm**: run the exact demo cases (MY P6, SG P6) that
      morning. The LLM cache (7-day TTL) makes pitch-time reruns fast and
      deterministic — that is the engine's own resilience feature, use it.
- [ ] One rehearsed **cacheless** run so we know the live timing: ~55 s with
      Gemini. Fine in Q&A if narrated; do not attempt inside the 8 minutes.
- [ ] Finder window open on `submission/outputs/` — if screen share fails, the
      rule is to **post the live output file (CSV/JSON) into Zoom chat** and
      continue Q&A as normal.
- [ ] Pitch deck open; demo video file local; GitHub repo tab open; submitted
      output package at hand. Judges may ask for any of them.
- [ ] Phone hotspot tested as backup network. If a member drops mid-answer the
      others continue — the clock does not stop.
- [ ] Demo runs **locally on the M4 Pro**. OCI A1 is a bonus URL only if the
      watcher has printed `DEPLOYED:` in `/tmp/ardea-watch.log` by Monday.

## 8-minute run of show (compressed from docs/demo-script.md)

| Clock | Beat |
| --- | --- |
| 0:00–0:45 | Problem + one-liner: country in → article-level, citation-verified P6/P7 mappings out. |
| 0:45–2:45 | Live MY P6 run in the UI: pipeline animates, lands on Provisions; click a scanned Act 709 §129 row; **`verify ↗`** opens PDF.js on page 2 with the quote highlighted over the scan. |
| 2:45–4:00 | Anti-hallucination gate: verbatim match passes, paraphrase is rejected — nothing unverified reaches the output (the 40 % accuracy story). |
| 4:00–5:30 | NEW-evidence discovery: SG reference-chase to the Transfer Regulations, rows tagged NEW (20 of the 40 accuracy points). |
| 5:30–6:30 | Architecture: hexagonal core, adapter swap Gemini↔Ollama↔stub, offline by default (the 30 % architecture story). |
| 6:30–7:45 | Baseline check (34 MY discrepancies), RDTII Score tab, the three downloads. Closing sentence lands right after the 7:00 warning. |

If the live run fails mid-presentation: **no rerun** — explain what happened
and pivot to the pre-warmed morning output already open in another tab. Engine
errors are part of the assessment; composure is too.

## Q&A preparation

Judges may ask us to run the prototype **live on a case they pick**. Every
Round 1 country (all 22 slices in `submission/outputs/`) runs; for a country
outside the corpus, say what discovery does and what it needs (sources), don't
improvise a claim.

Likely questions, one-line answers ready:

- How does verification work? Deterministic verbatim string match against the
  extracted source text; failures carry `excerpt_not_found_in_source`.
- OCR on scans? Image-only PDFs OCR'd with real page locators; measured CER
  0.0028 on the Act 709 fixture.
- Why the guide taxonomy, not the template tab? Both are supported profiles;
  guide is the default, `ARDEA_TAXONOMY` swaps them.
- What is NEW evidence? Provisions absent from the Round 1 baseline,
  discovered by reference-chasing, each citation-verified.
- Baseline discrepancies? ARDEA audited the official baseline itself: 34 for
  MY, 12 for SG, each with a sourced rationale.
