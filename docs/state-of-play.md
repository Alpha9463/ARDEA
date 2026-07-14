# ARDEA — State of Play

> **Canonical baseline. Read this first.** Any agent session — even with zero memory —
> should read this file and immediately know what is *shipped and verified* vs *left*.
> _Last verified: 2026-07-14 against `main` @ `614bd0a` (PRs #99–#120) by a 21-agent
> adversarial compliance audit (every claim below re-derived in code at HEAD); previously
> 2026-07-03 via CI run #212 + Docker #111. Organiser Drive re-checked 3 Jul — no
> materials newer than the local untracked copies._

## Orientation

ARDEA is the **ESCAP × KMITL Global Hackathon** submission: *country in →
article-level, citation-verified RDTII Pillar 6 & 7 mappings out*, anti-hallucination
enforced architecturally (schema-constrained generation + a deterministic verbatim
string-match that rejects any unverifiable citation before export). Goal: **win**.
Round 1 submission **20 Jul 2026** · live pitch **3 Aug** · finale Bangkok Oct.

One command, offline, zero keys: `python run.py --country SG --pillar 6`.
Demo bootstrap/pre-flight: `bash scripts/demo_setup.sh` (13 idempotent checks).

## Shipped and verified (do NOT rebuild)

- **Tests green · ruff clean · mypy clean in every env.** Full gate:
  `ruff check src tests eval && mypy src && pytest -m "not live" -q` (venv python).
  CI at HEAD (`1eeb98b`, run #212): 450 passed / 22 env-skips on the bare clone
  (skips = optional extras + untracked organiser files), green on py3.11 AND py3.12;
  ~476 locally with all extras installed.
- **Coverage**: all 11 economies × both pillars offline — SG/AU/MY + TH/CN/IN/ID/RU/LA/MN
  + **Timor-Leste** (the 20-pt bonus: Constitution s38 mines 7.1 = 0.5 partial;
  everything else cited absence rows; nothing fabricated).
- **Measured accuracy** (committed, `docs/eval-results.md`): **18/20 cells 100% recall**
  (LA 7.4 + MN 7.3 are documented honest gaps — gold itself contradictory/absent),
  citation fidelity 100% everywhere, alignment 100% in 19/20. Reproduce: `make eval-all`
  (organiser workbooks required locally under `Database/`, never committed).
- **Deliverable 2 packaged**: `make package` → `submission/outputs/` (22 slices,
  each official CSV schema-checked; TL_P6 deliberately header-only). Committed —
  regenerated at HEAD 14 Jul (the #114-era package predated the #119 backfill: MY
  now ships Act 709 + Last-Amended years + page-2 scanned locators; rationales
  ≤300 chars; official Last-Amended cells are bare years per template guidance).
  **Regenerate only from a checkout with `Database/` present** — without it the
  baseline discrepancies + inventory backfill silently vanish (`make package` warns).
- **Live proofs committed** (`docs/live-proof/`): real Gemini multilingual runs
  (verified 第四十条 / Статья 18 / มาตรา ๑๙ citations + `EN gloss:` notes) AND the
  open-weights swap on tape (`ARDEA_LLM=ollama`, qwen2.5:7b-instruct, 10 rows, $0).
- **Live dress rehearsal PASSED** (full stack: Playwright + SearXNG + Gemini):
  SG 22 rows/20 NEW/40 src · AU 5/0/40 · MY 8/3/45 · **TL hold-out 5/1/66** — 100%
  fidelity. Hardenings it exposed are merged: Gemini output-ceiling escalation,
  per-chunk failure isolation, `force_render_hosts` (WAF portals browser-first).
- **Malaysia 20-pt "error-checking"**: baseline-discrepancy report (34 MY findings,
  e.g. the PDPA anchor cited on a university mirror) — CSV + JSON + UI tab.
- **Official-CSV cell fidelity**: UN economy names, utf-8-sig BOM, single source URL,
  no empty required cells (absence rows → extended CSV), Last Amended backfilled from
  gold-verified timeframes (B.E.→CE converter wired). Guarded by `eval/assert_schema`.
- **UI**: baseline-check tab, indicator names/definitions, row filters, load-run JSON
  replay, OCR multi-page nav, click-to-source audit.
- **Cold-clone judge path verified**: fresh clone → `make setup` → run = ~1 min,
  7 rows (the 2 OCR rows need the optional `ocr` extra — graceful degradation).
- **Post-#115 fixes (PRs #117–#119)**: demo-script numbers refreshed against a live
  run (recording-ready — the old drift item is CLOSED); `demo_setup.sh` immune to
  leaked `ARDEA_*` shell vars + failures show output; Law Number backfill unblocked;
  multi-page scanned OCR emits real page locators; UI clarity pass.
- **arm64 image spot-check PASSED**: Docker run #109 (workflow_dispatch, 3 Jul,
  12m22s, `linux/amd64,linux/arm64`) — api + ui images built, compose validated.

## Landmines (unchanged)

- Use `.venv/bin/python` directly; **`uv run` / `make setup-all` / `.[all]` fail** on the
  deliberately-deferred pydantic 2.9.2 vs google-genai(≥2.12.5) pin. Gemini works in
  the pre-built venv. Fix recipe if ever forced (e.g. Gemini-in-Docker): bump pydantic
  to 2.12.x + httpx to 0.28.x, run the full gate, expect minor pydantic deprecations.
- Live Gemini: `ARDEA_LLM=gemini ARDEA_LLM_MODEL=gemini-2.5-flash` (must set the model).
  Only the Gemini key in `.env` works.
- Fixture rules: single-line `<p id="prNN">` provisions; verify BOTH extraction paths
  (`sys.modules['trafilatura']=None`); stub keywords are word-boundary matched;
  faithful-to-gold only — never fabricate (gold score 0 on a normal indicator = absence).
- Branch + PR, never commit to main; squash-merge on green CI (4 required-by-convention
  checks — GitHub branch protection needs Pro on private repos, returns 404).
- Organiser materials (`Database/`, `Assignments/`, templates, `introduction information/`)
  are untracked — read freely, never commit.

## What is left (as of 3 Jul)

| Owner | Item |
|---|---|
| **User** | #42 screen recording (≤10 min, scanned-PDF → citation) + pitch deck (12-section organiser template; ammunition: 18/20 @100%, Qwen swap on tape, multilingual live proof, TL bonus, MY error-checking) |
| **User** | Submission mechanics (private repo vs archive upload) + organiser Q&A: which taxonomy profile grades Round 1 (`guide` default vs `template`) |
| Operational | Run `infra/oci/watch.sh` in the days before 3 Aug (A1 capacity still "out of host capacity" as of 3 Jul); plan-B = local stack + cloudflared tunnel |
| **User** | Organiser Q&A remains open: which taxonomy profile grades Round 1 (`guide` default vs `template`) + article-level vs paragraph-level citation expectation (template Instructions say "article AND paragraph"; all 109 committed rows cite section-level) + submission upload channel |
| Optional | Paragraph-level `Article / Section` refs ("Section 129(1)" not "Section 129") — the template Instructions ask for paragraph granularity and the Overview deck's "strong row" shows it; deferred because refs are compared against guide-numbered gold (eval parity risk) — decide after organiser Q&A |
| Hygiene | Untracked `docs/rdtii-gap-recheck.md` is STALE (its open P0s — ollama wiring, CER proxy, page locators, template diff — were re-audited 14 Jul and are all closed at HEAD); delete it. `docs/pitch.md` was refreshed in #120 (old "refresh pitch.md" item CLOSED) |

## Environment state on the dev/demo Mac (3 Jul)

Ollama serving + qwen2.5:7b-instruct pulled · Docker Desktop + `ardea-searxng-1`
container · Playwright Chromium installed · `.env` has the working Gemini key.
Re-verify any time with `bash scripts/demo_setup.sh`.
