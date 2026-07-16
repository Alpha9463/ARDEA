# ARDEA — AI Tool for Digital Trade Regulatory Analysis

**Autonomous Regulatory Discovery & Evidence Analyser**

UN Global Hackathon on AI for Digital Trade Regulatory Analysis
Team: **ARDEA** | Round: **1**
Last updated: **2026-07-16**

> Give it an economy, get back **article-level, citation-verified RDTII Pillar 6 & 7 mappings** — discovered autonomously, every claim traceable to verbatim source text.

[![CI](https://github.com/Alpha9463/ARDEA/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

---

## What This Tool Does

This tool automates two tasks required by the UN Regional Digital Trade Integration Index (RDTII).

**Task 1 — Automated Evidence Discovery**
Given an economy name and a pillar, ARDEA crawls official government legal portals, gates every URL to an authoritative government domain *before* fetching, retrieves the relevant legislation (including scanned/image-only PDFs), and extracts clean, article-structured text — with no manual steps. It then **chases in-text legal cross-references** out of a statute to its amending acts and subsidiary regulations, which is where evidence beyond the sample kit comes from.

**Task 2 — Intelligent Mapping & Categorization**
The extracted text is mapped to specific RDTII indicator IDs. Each matched provision is recorded with an article-level citation, a **verbatim** text snippet, a location reference, and a Discovery Tag marking whether the provision was found independently (`NEW`) or matched a known example (`KNOWN`).

**What makes it different:** anti-hallucination is enforced **architecturally, not by prompting**. The model may only quote; a deterministic, no-LLM string match then relocates every quoted excerpt inside the real source document. If it cannot be relocated, the row is `REJECTED` and **never exported**. This is what catches the classic OCR distortion `"shall not transfer"` → `"shall transfer"`, which silently inverts the legal meaning.

**Mandatory scope:** Pillar 6 (Cross-border Data Flows) and Pillar 7 (Domestic Data Protection)
**Economies covered:** Singapore, Australia, Malaysia — all three Round-1 economies, both pillars (6 slices)

---

## Quick Start

> ⚠ **Required for Round 1 submission.** This runs **offline, with zero API keys and zero network access** — the defaults are offline-safe (deterministic stub model, hash embeddings, bundled fixture corpus). A reviewer needs nothing but Python.

### 1. Clone the repository

```bash
git clone https://github.com/Alpha9463/ARDEA.git
cd ARDEA
```

### 2. Set up the environment

```bash
# Python 3.11+ required (verified on 3.12)
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -e ".[extract]"
```

> There is no `requirements.txt`: dependencies live in [`pyproject.toml`](pyproject.toml), all **pinned exactly** (no `latest`). `.[extract]` is all the offline path needs. For the full toolchain use `pip install -e ".[dev,extract,eval,llm]"`, or `make setup` if you have [`uv`](https://github.com/astral-sh/uv).

### 3. Configure API keys

**Not required.** The tool runs end-to-end with no keys. Only do this for a *live* run against real portals:

```bash
cp .env.example .env
```

```bash
ARDEA_LLM=deepseek               # or: stub (default), anthropic, gemini, ollama
ARDEA_LLM_MODEL=deepseek-chat    # see "Swapping the LLM" below
ANTHROPIC_API_KEY=sk-...         # leave blank for stub / self-hosted models
ARDEA_OCR=tesseract              # or: paddle
ARDEA_CRAWLER=playwright         # or: fixture (default, offline)
ARDEA_SEARCH=searxng             # or: seed (default, offline)
```

### 4. Run the tool

```bash
python run.py --country SG --pillar 6
```

**Verified output** (clean venv, Python 3.12, no keys, no network):

```
✓ SG · Pillar 6 · taxonomy=guide · model=stub-deterministic-v1+ocr:tesseract+tax:guide
  rows=6  new_evidence=3  sources=13  cost=$0.0000  (2.46s)
```

Results are written to `data/outputs/SG_P6/` — see [Output Format](#output-format).

Inputs are forgiving: `--country Singapore`, `sg`, or the mis-spelling `Singapor` all resolve to SG. An unknown economy fails loudly with the supported list.

---

## Full Usage

```bash
python run.py \
  --country "Malaysia" \        # name, ISO code, or a typo — all resolve
  --pillar 7 \                  # 6 or 7
  --taxonomy guide \            # guide (default, RDTII 2.1) or template
  --llm stub \                  # stub | deepseek | anthropic | gemini | ollama
  --out data/outputs/
```

### Run every economy × pillar slice

```bash
for cc in SG AU MY; do for p in 6 7; do python run.py --country $cc --pillar $p; done; done
```

### Run on a raw provision (paste a clause, skip discovery)

```bash
python run.py --country SG --pillar 6 --text "An organisation shall not transfer any personal data to a country or territory outside Singapore except in accordance with requirements prescribed under this Act."
```

### Live portal crawl (SG / AU / MY)

The live path navigates the **real** portals — `sso.agc.gov.sg`, `legislation.gov.au`, `lom.agc.gov.my` — with a headless browser, retrieves full statutes, and reference-chases amending/subsidiary law. The crawler honours `robots.txt`, identifies itself as `ARDEABot`, and rate-limits per host.

```bash
pip install -e ".[extract,crawl,ocr]"
playwright install --with-deps chromium
docker compose -f infra/docker-compose.yml up -d searxng

cp .env.live.example .env
ARDEA_CRAWLER=playwright ARDEA_SEARCH=searxng SEARXNG_URL=http://localhost:8888 \
  python scripts/live_smoke.py --countries SG,AU,MY --pillar 6
```

This is a **manual / demo-day** check, not a CI gate — live portals change, rate-limit, and render with JavaScript. The offline fixtures keep the deterministic suite green; this proves the same pipeline runs against real sources. `live_smoke.py` exits non-zero unless every economy yields citation-verified rows.

---

## Architecture Overview

```
Input: Economy + Pillar
    │
    ▼
┌─────────────────────────────────────────────┐
│  TASK 1 — Evidence Discovery                │
│                                             │
│  1. Discovery Agent (bounded frontier BFS)  │
│     └─ Authority gate BEFORE fetch          │
│     └─ Navigates gov. portal hierarchy      │
│     └─ Reference-chases to subsidiary law   │
│                                             │
│  2. Document Processor                      │
│     └─ Fetch → type-route (HTML/PDF/scan)   │
│     └─ OCR if scanned (+ measured CER)      │
│     └─ Article-boundary chunking (§§)       │
└─────────────────────────────────────────────┘
    │  Clean structured text + real char offsets
    ▼
┌─────────────────────────────────────────────┐
│  TASK 2 — Mapping & Categorization          │
│                                             │
│  3. Retrieval (hybrid, recall-guarded)      │
│     └─ cosine ≥ 0.45  OR  keyword hit       │
│                                             │
│  4. LLM Mapping (schema-constrained)        │
│     └─ Maps provision → RDTII indicator     │
│     └─ Extracts verbatim snippet ONLY       │
│                                             │
│  5. Verification (deterministic, no LLM)    │
│     └─ Relocate excerpt in real source      │
│     └─ FAIL → REJECTED, never exported      │
│                                             │
│  6. Calibrate → route → score (Zone 3)      │
└─────────────────────────────────────────────┘
    │
    ▼
Output: 13-column CSV + extended CSV + JSON + logs + cost
```

The core is **hexagonal (ports & adapters)**: a pure `domain/` depends on nothing, every external concern is a `typing.Protocol` port, and [`container.py`](src/ardea/container.py) is the **only** module that selects implementations — driven entirely by `ARDEA_*` env vars.

### Key modules

| Module | File | Description |
| :--- | :--- | :--- |
| Composition root | `src/ardea/container.py` | The only place adapters are chosen. 24 `ARDEA_*` env vars |
| Ports (11) | `src/ardea/ports/__init__.py` | Search · Authority · Crawler · Extractor · OCR · Embedding · LLM · Verifier · Store · Trace · Graph |
| Discovery Agent | `src/ardea/pipeline/discovery.py` | Bounded frontier BFS + reference-chaser |
| Authority gate | `src/ardea/adapters/authority.py` | 4-tier government-domain whitelist, applied pre-fetch |
| Portal Crawler | `src/ardea/adapters/crawler/__init__.py` | `PlaywrightCrawler` (live) / `FixtureCrawler` (offline) + cache + fallback |
| OCR Processor | `src/ardea/adapters/ocr/__init__.py` | Tesseract / PaddleOCR, with character-error-rate vs ground truth |
| Chunker | `src/ardea/adapters/extract/chunker.py` | `ArticleBoundaryChunker` — splits on real legal drafting, not token windows |
| Embedder | `src/ardea/adapters/embed/__init__.py` | `HashEmbedding` (offline) / `bge-m3` |
| LLM contract | `src/ardea/llm_contract.py` | Anti-hallucination system prompt + response schema |
| Mapper | `src/ardea/pipeline/nodes.py` | Rank → constrained LLM → verify → route |
| **Verifier** | `src/ardea/domain/verification.py` | **Deterministic verbatim match — the guarantee** |
| Confidence | `src/ardea/domain/confidence.py` | Calibrated log-linear opinion pool (not the model's self-report) |
| Scoring (Zone 3) | `src/ardea/domain/scoring.py` | RDTII 0 / 0.5 / 1 + weighted pillar score |
| Discovery tag | `src/ardea/domain/discovery.py` | NEW / KNOWN at article level |
| Output Writer | `src/ardea/pipeline/export.py` | Writes the five artifacts |

See [`docs/architecture.md`](docs/architecture.md), the ADRs in [`docs/adr/`](docs/adr/), and [`docs/state-of-play.md`](docs/state-of-play.md) for an honest, verified status baseline.

---

## Swapping the LLM

*Required by the hackathon rubric (No Vendor Lock-in).* The LLM layer is a single port with several adapters; switching is **one env var, no code change**.

### Use the deterministic stub (default — no keys, no network)

```bash
ARDEA_LLM=stub
```

### Use a self-hosted open-weight model (Ollama)

```bash
ollama pull qwen2.5:7b-instruct
ollama serve
```

```bash
ARDEA_LLM=ollama
ARDEA_LLM_MODEL=qwen2.5:7b-instruct
# No API key needed. Fully self-hosted, $0.00.
```

### Use DeepSeek (cheap commercial default)

```bash
ARDEA_LLM=deepseek
ARDEA_LLM_MODEL=deepseek-chat
ANTHROPIC_API_KEY=sk-...          # DeepSeek exposes an Anthropic-compatible endpoint
```

### Use Claude or Gemini

```bash
ARDEA_LLM=anthropic   ARDEA_LLM_MODEL=claude-haiku-4-5-20251001   ANTHROPIC_API_KEY=sk-...
ARDEA_LLM=gemini      ARDEA_LLM_MODEL=gemini-2.5-flash            GEMINI_API_KEY=...
```

> ⚠ Always set `ARDEA_LLM_MODEL` explicitly when switching provider — otherwise a model id left in `.env` leaks to the new provider.

### Automatic fallback

Set `ARDEA_LLM_FALLBACK` and a failing commercial primary re-routes to self-hosted open weights automatically. `LlmUsage.model` records who actually served each call, so provenance stays honest.

### Adding a new LLM provider

1. Add a class in `src/ardea/adapters/llm/` implementing `LlmPort` (`structured_generate` + `model_id`). It is a `Protocol` — no inheritance required.
2. Register the profile in [`configs/models.yaml`](configs/models.yaml) with its `cost_per_mtok`.
3. Wire the name in `_llm_from_profile` in [`src/ardea/container.py`](src/ardea/container.py).

No pipeline code changes.

---

## Swapping the OCR Engine

| Engine | Config value | Notes |
| :--- | :--- | :--- |
| Tesseract 5 | `tesseract` | Default. Free, open-source, self-hosted |
| PaddleOCR | `paddle` | Good multilingual support; self-hosted |

Change `ARDEA_OCR` in `.env` — no code changes. OCR quality is measured as a **character error rate** against ground truth; a row whose CER exceeds 5% is automatically demoted from `AUTO_ACCEPT` to `REVIEW`.

The same pattern applies to every port: `ARDEA_CRAWLER`, `ARDEA_SEARCH`, `ARDEA_EMBED`, `ARDEA_STORE`, `ARDEA_VERIFIER`, `ARDEA_GRAPH`, `ARDEA_TAXONOMY`.

---

## Supported Economies & Portals

| Economy | Official Portal | Language | Notes |
| :--- | :--- | :--- | :--- |
| Singapore | sso.agc.gov.sg | English | Machine-readable HTML + PDF; scanned-PDF twin bundled |
| Australia | legislation.gov.au | English | Machine-readable; APP 8 lives in Schedule 1 |
| Malaysia | lom.agc.gov.my | English / Malay | Mixed scanned and digital |

Country resolution also recognises the eight final-round economies (TH, CN, IN, ID, RU, LA, MN, TL); adding one is a `configs/authorities.yaml` seed plus a known-provisions file — no pipeline change.

---

## Output Format

Each run writes **five** artifacts to `data/outputs/<ECONOMY>_P<n>/`:

| File | For |
| :--- | :--- |
| `SG_P6.csv` | **Policy judge** — the 13-column official template, reviewable row-by-row in Excel |
| `SG_P6_extended.csv` | **Technical judge** — 19 columns: the official set plus Pillar, Coverage, Sector, Relevance, RDTII Score, Flag for Review |
| `SG_P6.json` | **Technical judge** — provisions + `pillar_score` + run metadata |
| `discovery_log.json` | Every source seen, and how the authority gate judged it |
| `cost_estimate.json` | Token + USD accounting for the run |

### CSV — exact official column order

Columns match `OUTPUT_TEMPLATE_31MAY.xlsx` exactly and are asserted by `tests/unit/test_output_schema.py` and `python -m eval.assert_schema`.

| # | Column | Required | Description |
| :- | :--- | :--- | :--- |
| 1 | Economy | Required | Official UN economy name |
| 2 | Law Name | Required | Full official statute name and year |
| 3 | Law Number / Ref | Optional | Official act/law number (e.g. Act 709) |
| 4 | Last Amended | Required | Year of most recent amendment; blank if never amended |
| 5 | Indicator ID | Required | RDTII code (e.g. P6-I1, P7-I3) |
| 6 | Article / Section | Required | Exact article and paragraph |
| 7 | Discovery Tag | Required | NEW = independent find; KNOWN = sample kit |
| 8 | Location Reference | Optional | PDF: page number; HTML: URL anchor or section path |
| 9 | Verbatim Snippet | Required | Exact quoted text — guaranteed to string-match the source |
| 10 | Mapping Rationale | Optional | Max 300 chars: why this provision maps to this indicator |
| 11 | Source URL | Required | Direct URL to the law on the official government portal |
| 12 | Confidence | Optional | Calibrated certainty (0.00–1.00) — **derived, not self-reported** |
| 13 | Notes | Optional | OCR issues, review status, cross-references |

### JSON — extended metadata for the technical judge

Same fields plus: `ocr_quality_cer`, `processing_time_seconds`, `raw_context` (±160 chars around the citation), `semantic_score`, `keyword_score`, `served_by`, `self_reported_confidence`, `confidence_rationale`, `reasoning_trace`, and the Zone-3 `pillar_score`.

`confidence_rationale` reconstructs the confidence number term by term, so any figure can be audited by hand:

```
prior -0.70; verbatim✓ +0.80; relevance 0.66 +0.42; self-report 0.66 +0.13;
NLI abstain +0.00; semantic n/a +0.00; keyword 0.12 +0.14 -> logit +0.78 -> 0.686
```

---

## Actual Cost Per Document

*Required by the hackathon rubric for UN sustainability assessment.*

### Measured — offline profile (the default, reproducible by any judge)

| Component | Engine used | Measured cost |
| :--- | :--- | :--- |
| Crawling | `FixtureCrawler` (self-hosted) | **$0.0000** |
| OCR | Tesseract 5 (self-hosted) | **$0.0000** |
| Embedding | `HashEmbedding` (self-hosted) | **$0.0000** |
| LLM mapping | `stub-deterministic-v1` | **$0.0000** |
| **Total (offline stack)** | | **$0.0000 per document** |

**Measured on:** 2026-07-16, clean venv, Python 3.12, Windows, no network.
**Command:** `python run.py --country SG --pillar 6` → `data/outputs/SG_P6/cost_estimate.json`
**Wall-clock:** 2.46 s for the full SG × P6 slice (3 documents).
**Token counts across all six slices:** 7,702 input / 560 output.

Cost accounting is real, not decorative: `cost_estimate.json` multiplies measured token counts by the `cost_per_mtok` rates in [`configs/models.yaml`](configs/models.yaml), and a **cache hit reports zero usage** so cost is never overstated.

### Measured — live commercial profile (real portals + Gemini)

A full end-to-end live run — real government portals (Playwright), SearXNG discovery, Gemini 2.5 Flash mapping, LLM cache disabled so every document is billed:

| Component | Engine used | Measured cost |
| :--- | :--- | :--- |
| Crawling | `PlaywrightCrawler` (self-hosted) | **$0.0000** |
| Search | SearXNG (self-hosted) | **$0.0000** |
| OCR | Tesseract 5 (self-hosted) | **$0.0000** |
| Embedding | `HashEmbedding` (self-hosted) | **$0.0000** |
| LLM mapping | Gemini 2.5 Flash | **$0.0048 / 7 docs** |
| **Total (live commercial stack)** | | **≈ $0.0007 per document** |

**Measured on:** 2026-07-16, `ARDEA_CRAWLER=playwright ARDEA_SEARCH=searxng ARDEA_LLM=gemini ARDEA_LLM_MODEL=gemini-2.5-flash ARDEA_LLM_CACHE_TTL_S=0 python run.py --country SG --pillar 6`
**Token counts:** 25,480 input / 5,638 output → $0.0048 across 7 documents.
**Wall-clock:** 152.7 s for the full SG × P6 slice (network-bound, not compute-bound).

The only paid component is the LLM; everything else in the stack is self-hosted and free. Cost accounting is real, not decorative: `cost_estimate.json` multiplies measured token counts by the `cost_per_mtok` rates in [`configs/models.yaml`](configs/models.yaml), and a **cache hit reports zero usage** so cost is never overstated.

### Other profiles

| Profile | Rate (USD / 1M tokens) | Est. / document |
| :--- | :--- | :--- |
| Gemini 2.5 Flash (measured above) | $0.10 in / $0.40 out | **≈ $0.0007** |
| DeepSeek `deepseek-chat` | $0.27 in / $1.10 out | ≈ $0.002 |
| Claude Haiku 4.5 | $1.00 in / $5.00 out | ≈ $0.008 |
| Qwen2.5-7B via Ollama (open-weight fallback) | **$0.00 / $0.00** — self-hosted | **$0.00** |

**The open-weight swap is always $0.00 per document** — `ARDEA_LLM=ollama` runs the identical pipeline on self-hosted Qwen2.5-7B with no API spend at all.

---

## Known Limitations

*Transparency here builds credibility. These are real and verified, not hedges.*

- **Article/paragraph granularity.** `Article / Section` is refined to the paragraph the excerpt actually quotes — `Section 26(1)`, not bare `Section 26` — recovered deterministically from the excerpt's own marker and, when the model starts mid-provision, from the surrounding source text. It **never fabricates**: when the governing subsection genuinely can't be established from the source, the row keeps the bare-but-true section rather than a guessed paragraph. So a minority of live rows still read `Section N` — that is the honest floor, not a defect.
- **Offline numbers are pipeline proof, not real-world recall.** The bundled fixtures are abridged stand-ins for the real statutes, and the default model is a deterministic stub. The six slices prove the pipeline end-to-end; they are **not** a measure of live extraction quality, and the fixture-derived snippets should not be read as audited citations against the live portals.
- **Accuracy is asserted, not measured here.** `make eval` scores recall against the organisers' Round 1 Database workbook, which is gitignored and absent from a bare clone. The harness exists and runs where that file is present.
- **No live dress rehearsal yet.** The live crawl path is implemented and unit-tested (robots, throttling, HTTP-vs-browser routing) but has not been run end-to-end against the real portals.
- **Coverage detection resolves `unknown` on the bundled fixtures.** The horizontal/sectoral detector is real and tested, but the fixture text does not trip its patterns, so the Coverage column ships empty offline and scoring falls back to a default.
- **One row = one law + one URL.** Act → Decree → Rule chains, and reference-chased amendments, cannot yet be joined into a single provision row.
- **Non-English text and foreign calendars are not handled.** No translation layer; no B.E. → CE date conversion. Required for the final round (Thailand), not for Round 1.
- **Precision over recall, visibly.** Calibrated confidence sits below the 0.75 auto-accept line without corroboration, so most substantive rows carry `Flag for Review = Yes`. This is by design — a verified quote alone is not treated as proof — but it means the CSV shows a lot of flags.
- **Confidence coefficients are hand-set from domain priors,** not fitted to a labelled set. `scripts/calibration_report.py` reports Brier score and ECE over an illustrative set; a real labelled slice would let the same metrics fit the coefficients properly.

---

## Running the Test Suite

```bash
pip install -e ".[dev,extract]"
pytest -q
```

**214 passed, 9 skipped** — fully offline, no keys, no network. The suite is hermetic: `tests/conftest.py` forces the offline adapter profiles into the environment so a developer's `.env` cannot leak into a test run.

| Test file | What it tests |
| :--- | :--- |
| `tests/unit/test_verification.py` | The verbatim match — the core guarantee |
| `tests/unit/test_misinterpretation_traps.py` | Adversarial false positives (a bank secrecy duty is *not* a transfer ban) |
| `tests/unit/test_confidence.py` | The calibration formula, term by term |
| `tests/unit/test_known_provisions.py` | NEW/KNOWN tagging + Round-1 URL reuse (SG/AU/MY) |
| `tests/unit/test_ocr.py` | OCR + character error rate |
| `tests/unit/test_output_schema.py` | Official 13-column order/count |
| `tests/unit/test_live_adapters.py` | robots.txt, throttling, SearXNG filtering (offline-safe) |
| `tests/integration/` (7 files) | End-to-end slices, discovery agent, scanned-PDF path, raw-text mode |

The 8 skips are environmental, not failures: OCR tests skip without `pytesseract`/`PIL`; one skips because the organisers' template `.xlsx` is untracked.

```bash
make ci        # ruff + format-check + mypy (strict) + pytest — the full gate
```

---

## Reproducing the Sample Kit Results

```bash
pip install -e ".[eval]"
# Place the organisers' workbook at:
#   samples/ESCAP-RDTII-2.1_ Round 1 Database.xlsx
make eval                                  # SG, Pillars 6 & 7
python -m eval.run --countries SG,AU,MY --pillars 6,7
```

Outputs `eval/report.md` + `eval/report.json` with **indicator recall**, **NEW-evidence count**, and **citation-fidelity rate** per economy × pillar.

Validate any CSV against the official schema:

```bash
python -m eval.assert_schema data/outputs/SG_P6/SG_P6.csv
```

---

## Team

| Role | Name | Responsibility |
| :--- | :--- | :--- |
| Technical Lead | Alex Anderson | AI architecture, pipeline, verification |
| Substantive Lead | Abdallah Azazy | Legal/policy analysis, indicator taxonomy, output QA |
| Engineering | Youssef Hassan | Discovery, adapters, audit UI |

Repository: **https://github.com/Alpha9463/ARDEA**

---

## License

Released under the **Apache License 2.0** in accordance with the hackathon submission requirements. See [LICENSE](LICENSE).

Components are OSI open-source / open-weight, with a preference for permissive licensing — ARDEA prefers Qwen2.5 (Apache-2.0) over Llama-licensed weights for clean redistribution. Copyleft components (PyMuPDF AGPL, trafilatura GPL, Neo4j GPL) sit behind ports and are individually swappable or optional, so no copyleft obligation is inherited by the core. See [`docs/adr/0005-llm-strategy.md`](docs/adr/0005-llm-strategy.md).

---

## Key Dates

| Date | Milestone |
| :--- | :--- |
| 1–5 June 2026 | Substantive workshops (RDTII framework, legal text decoding) |
| 11–15 June 2026 | Technical workshops (RAG, OCR stack, responsible AI) |
| **20 July 2026** | **Round 1 submission deadline** |
| 31 July 2026 | Shortlist announced (rubric gate) |
| 3 August 2026 | Live online pitching session — the engine must run in real time |
| 5 August 2026 | Finalists announced — advance to Bangkok |
| October 2026 | Grand Finale — Bangkok |

---

## Acknowledgements

Built for the UN Global Hackathon on AI for Digital Trade Regulatory Analysis, organised by **UNESCAP** and **KMITL**.

Indicator 6.5 is sourced from the **TAPED** dataset (Trade Agreement Provisions on Electronic Commerce and Data, Burri et al., University of Lucerne). Legal text is retrieved from Singapore Statutes Online, the Australian Federal Register of Legislation, and Laws of Malaysia.
