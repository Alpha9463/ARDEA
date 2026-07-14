# ARDEA — the pitch

> Give it a country, get back **article-level, citation-verified RDTII Pillar 6 & 7 mappings** — discovered autonomously, every claim traceable to verbatim source text.

ARDEA is a self-hostable AI pipeline for the UN/ESCAP × KMITL **Global Hackathon on Using AI for Digital Trade Regulatory Analysis**. It automates **Zone 1 (discover → retrieve)** and **Zone 2 (extract → map → cite)** of the RDTII data-collection workflow ([`README.md:5`](../README.md)). This document is the judging narrative; the [`architecture`](architecture.md) is the map, the [ADRs](adr/) hold the *why*, and the **measured numbers** live in [`docs/eval-results.md`](eval-results.md) (reproduce with `make eval-all`).

---

## The problem

Building the RDTII (Regional Digital Trade Integration Index) database is, today, manual legal research at scale. For every economy and every indicator under Pillars 6 (cross-border data policies) and 7 (domestic data protection & privacy), a human must:

1. **Find** the right primary law on a government portal — the act, *and* its amending acts and subsidiary regulations.
2. **Read** it (often a scanned PDF), locate the operative clause, and **map** it to the correct RDTII indicator.
3. **Cite** it exactly, so a reviewer can audit the claim against the source text.

This is slow, and — critically — error-prone in ways that matter for a policy-grade instrument:

- **Coverage gaps.** Easy to miss an amending act or a subsidiary regulation that changes the answer.
- **Citation drift.** A clause paraphrased, mis-quoted, or distorted by OCR (`"shall not transfer"` read as `"shall transfer"`) silently inverts the legal meaning.
- **No audit trail.** When a number is challenged, there's no fast way to relocate the exact words in the exact document.

Throwing a chatbot at this makes it *worse*: an LLM will happily invent a plausible-sounding citation. The bottleneck is not generation — it is **trustworthy, auditable** generation.

## The solution

ARDEA: **country in → citation-verified Pillar 6/7 mappings out**, with anti-hallucination enforced **architecturally** — schema-constrained generation plus a deterministic verbatim string-match that rejects any unverifiable citation *before* export ([`README.md:5`](../README.md)).

One command, fully offline, zero API keys ([`README.md:24`](../README.md)):

```bash
python run.py --country SG --pillar 6
```

This works out of the box because the defaults are offline-safe — stub LLM, hash embeddings, fixture crawler, seed search, in-memory store ([`src/ardea/config/settings.py:3-4,27-34`](../src/ardea/config/settings.py)). A reviewer with no keys and no network still gets a real run. The verified terminal output is:

```
✓ SG · Pillar 6 · taxonomy=guide · model=stub-deterministic-v1+ocr:tesseract+tax:guide
  rows=9  new_evidence=5  sources=15  cost=$0.0000  (4.33s)
```

— a deterministic stub model id and `cost=$0.0000`, writing six artifacts to `data/outputs/SG_P6/` (numbers verified against a live run in [`docs/demo-script.md`](demo-script.md)).

It produces **six files, each aimed at a specific reader** ([`docs/demo-script.md`](demo-script.md); [`src/ardea/pipeline/export.py`](../src/ardea/pipeline/export.py)):

| File | For |
|---|---|
| `SG_P6.csv` | **Policy judge** — the 13-column official submission template (UN economy names, utf-8-sig BOM, single Source URL, schema-checked), reviewable row-by-row in Excel |
| `SG_P6_extended.csv` | **Technical judge** — 20-column extended CSV: the official columns plus Pillar / Coverage / Sector, calibrated confidence, relevance, per-row score, the legal-ambiguity review flag, and a separate below-auto-accept needs-verification signal |
| `SG_P6.json` | **Technical judge** — provisions + the Zone-3 `pillar_score` + run metadata (model I/O, reasoning traces, OCR CER) |
| `SG_baseline_discrepancies.csv` | **Error-checking deliverable** — citation-quality issues found in the organisers' own Round-1 legal inventory (34 findings for MY) |
| `discovery_log.json` | Every source seen and how the authority gate judged it |
| `cost_estimate.json` | Token + USD accounting for the run |

And the load-bearing guarantee: **every row carries a verbatim snippet that string-matches its source document — or it is not exported** ([`README.md:46`](../README.md)).

## What is novel

Six things set ARDEA apart, and each is implemented (not aspirational) on the part of the system we claim it for.

### 1. Architectural anti-hallucination

Prompt instructions like "quote exactly" are not a guarantee. ARDEA makes citation fidelity an **invariant**, via three mechanisms ([ADR-0006](adr/0006-citation-verification.md):10-22):

1. **Constrained generation** — the LLM returns a fixed schema with a `verbatim_excerpt` field; it may only quote.
2. **Deterministic verbatim verification** ([`domain/verification.py`](../src/ardea/domain/verification.py)) — a *no-LLM* check relocates the quoted excerpt in the real source text. It is tolerant of benign noise (whitespace runs, smart quotes, en/em dashes) but **never of paraphrase**, and it rejects anything shorter than `MIN_EXCERPT_CHARS = 12` as too weak to audit ([`src/ardea/domain/verification.py:25,77-90`](../src/ardea/domain/verification.py)). On success it canonicalises the citation to the *document's own text* (`source[start:end]`), not the model's reformatted copy ([`src/ardea/domain/verification.py:85-89`](../src/ardea/domain/verification.py)).
3. **Optional independent DeBERTa NLI second opinion** (`VerifierPort`) — an uncorrelated classifier that routes disagreements to a CONFLICT queue. It is *optional*: the default `NoopVerifier` abstains (`None`) and the deterministic verbatim match is always-on regardless ([`src/ardea/adapters/verify/__init__.py:13-21`](../src/ardea/adapters/verify/__init__.py)); enable it with `ARDEA_VERIFIER=deberta` after installing the `verify` extra (`pip install -e ".[verify]"`).

If the verbatim check fails, the mapping is marked `REJECTED` and **never exported** ([`src/ardea/pipeline/nodes.py:162-169`](../src/ardea/pipeline/nodes.py); [`src/ardea/pipeline/runner.py:72-73`](../src/ardea/pipeline/runner.py)). This is precisely what catches the OCR distortion `"shall not transfer"` → `"shall transfer"` ([ADR-0006](adr/0006-citation-verification.md):24-31; [`README.md:73`](../README.md)) — reproducible offline via the `verify_excerpt` REPL beat in [`docs/demo-script.md`](demo-script.md), with the full scanned-PDF walkthrough in the runbook video ([`docs/runbook.md:33-36`](runbook.md)).

### 2. Dual, switchable indicator taxonomy

The provided materials *conflict* on what Pillar 6/7 indicators mean — the RDTII Guide / Round 1 Database uses one decomposition, the submission `OUTPUT_TEMPLATE` uses a GDPR-style one — yet the **output codes (`P6-I1…`, `P7-I5`) are identical; only the meanings differ** ([ADR-0004](adr/0004-dual-indicator-taxonomy.md):6-18). ARDEA encodes **both** as profiles in [`configs/indicators.yaml`](../configs/indicators.yaml), defaulting to `guide`, switchable with `--taxonomy guide|template` or `ARDEA_TAXONOMY` ([`src/ardea/cli.py:28,48-49`](../src/ardea/cli.py)). A taxonomy change is a config edit, not a code change.

### 3. Autonomous discovery + NEW evidence

Discovery is not a fixed list of URLs. A bounded **frontier crawler** ([`pipeline/discovery.py`](../src/ardea/pipeline/discovery.py)) seeds from an **authority gate** ([`adapters/authority.py`](../src/ardea/adapters/authority.py)) that whitelists government domains in three tiers (per-country seeds → known per-country domains → generic gov-TLD suffixes) and quarantines everything else **before fetch** ([`src/ardea/adapters/authority.py:39-67`](../src/ardea/adapters/authority.py)), then **chases in-text legal cross-references** to subsidiary/amending law via a pure extractor ([`src/ardea/domain/references.py`](../src/ardea/domain/references.py)). In the offline SG run this surfaces the **PDPA Transfer Regulations** (`Section 9 / 10`) by following a citation out of the Act — provisions no seed pointed at. Every find is then tagged **NEW** or **KNOWN**: KNOWN only if `(country, normalized law, normalized article ref)` matches the sample-kit registry; anything ARDEA surfaces independently is **NEW** ([`src/ardea/domain/discovery.py:1-11,47-50`](../src/ardea/domain/discovery.py)).

> **Status:** the "known" registries are **populated from the organiser databases for all 11 target economies** ([`data/known_provisions/`](../data/known_provisions/) — SG, AU, MY, TH, CN, IN, ID, RU, LA, MN, TL), so the split is real everywhere: in the offline SG run PDPA Section 26 tags **KNOWN** (it's in the database) while the reference-chased Transfer Regs and the other PDPA sections tag **NEW** — `new_evidence=5` of `rows=9`. "NEW" therefore means *beyond the official database*, not beyond an empty list. Each registry also carries **official source URLs**, so a rediscovered surveyed law **reuses its canonical government URL** (Singapore Statutes Online / Federal Register of Legislation / Laws of Malaysia) instead of leaving Source URL blank ([`src/ardea/config/loaders.py`](../src/ardea/config/loaders.py); [`src/ardea/domain/discovery.py`](../src/ardea/domain/discovery.py) `urls_for`).

### 4. Hexagonal, modular backend

A **pure domain core** (models, indicator registry, verifier, scoring) depends on nothing; every external concern is a `typing.Protocol` port with one or more adapters ([ADR-0002](adr/0002-hexagonal-architecture.md):10-14). [`container.py`](../src/ardea/container.py) is the **only** module that knows which adapter implements which port ([`src/ardea/container.py:1-6`](../src/ardea/container.py)) — so swapping LLM, OCR, search, crawler, store, or verifier is a config change, never a pipeline rewrite.

### 5. Self-hostable, free, open-weight-capable

The LLM layer is **one Anthropic-SDK adapter** parameterised by `base_url` + `model`; because DeepSeek exposes an Anthropic-compatible endpoint, the same code path drives DeepSeek *and* Claude ([ADR-0005](adr/0005-llm-strategy.md):10-14). Swapping to fully self-hosted open weights is **one env var, no code change** ([`README.md:54-57`](../README.md)):

```bash
ARDEA_LLM=ollama python run.py --country SG --pillar 6   # Qwen2.5-7B, fully self-hosted
```

ARDEA prefers Qwen2.5 (Apache-2.0) over Llama-licensed weights for clean licensing ([ADR-0005](adr/0005-llm-strategy.md):22-27), and is itself Apache-2.0. **This swap is proven, not promised**: a committed live proof shows `ARDEA_LLM=ollama` driving qwen2.5:7b-instruct end-to-end — 10 rows, $0.00, citations verbatim-verified ([`docs/live-proof/`](live-proof/)). The live stack targets free OCI Ampere A1 (arm64), and CI builds + validates the multi-arch (amd64+arm64) images (ADR-0007; Docker workflow, `workflow_dispatch`).

### 6. Scored, calibrated, and triaged — not just extracted

A verified citation is the floor, not the ceiling. Each exported row also carries the scored, calibrated signals a policy-grade instrument needs — all derived deterministically, none of them the model's self-report:

- **Zone-3 indicator scoring, wired into the runner.** Accepted mappings aggregate into the RDTII `0 / 0.5 / 1` per-indicator score and a pillar-weighted `pillar_score`, with inverted "Lack of…" absence indicators handled correctly ([`src/ardea/pipeline/runner.py:140`](../src/ardea/pipeline/runner.py) `_score_pillar`; [`src/ardea/domain/scoring.py`](../src/ardea/domain/scoring.py); `pillar_score` at [`src/ardea/domain/models.py:409`](../src/ardea/domain/models.py)). The offline SG P6 run scores `pillar_score=0.55` across five indicators.
- **Calibrated, evidence-derived confidence (not the LLM's).** Confidence is a log-linear opinion pool over independent signals — relevance, NLI agreement, semantic similarity, keyword support — *not* the model's stated number, which is captured separately as a down-weighted `self_reported_confidence` ([`src/ardea/domain/confidence.py:121`](../src/ardea/domain/confidence.py) `calibrate_confidence`). Live SG P6 row: calibrated `confidence=0.686` vs `self_reported_confidence=0.66`.
- **A relevance gate distinct from confidence, with a government-data carve-out.** Relevance is assessed separately from confidence, and a deterministic backstop excludes measures that apply only to *government* data from scoring where the indicator's scope says so ([`src/ardea/domain/relevance.py:42-56`](../src/ardea/domain/relevance.py)).
- **First-class `flag_for_review`.** Every row exposes an explicit review flag (rendered `Yes`/`No` in the official CSV), so a reviewer can triage borderline rows at a glance ([`src/ardea/domain/models.py:317,383`](../src/ardea/domain/models.py)) — the "precision over recall" stance made visible.
- **P6-I5 binding cross-border commitments, cited and scored.** Indicator 6.5 is sourced from the **TAPED** treaty dataset (binding cross-border data-flow commitments), not from statutes, so it is scored from recorded agreements instead of left blank ([`src/ardea/domain/commitments.py`](../src/ardea/domain/commitments.py); [`data/commitments/`](../data/commitments/) — 7 economies).

## How it works — the L1…L6 zones

ARDEA is a hexagonal pipeline with six layers. The runner orchestrates discover → ingest → map in order ([`src/ardea/pipeline/runner.py:61-68`](../src/ardea/pipeline/runner.py)).

```
country ─▶ L1 Discover ─▶ L2 Extract ─▶ L3 Store ─▶ L4 Map+Verify ─▶ L5 Export ─▶ L6 Audit UI
          SearXNG +        HTML/PDF/OCR   in-memory   semantic filter   CSV/JSON     FastAPI+React
          authority gate   article chunk  (per run)   → LLM (schema)    +logs        PDF.js side-by-side
          + ref-chaser                                → verbatim verify
```

> This whole diagram is on `main` (PRs #1–#121 merged): reference-chaser, PDF.js side-by-side audit, OCR with multi-page locators, baseline error-checking, Zone-3 scoring, and the live crawl stack (SearXNG + Playwright, WAF-portal browser-first rendering) all ship. The critical path runs end-to-end offline with zero keys, in every one of the 22 economy×pillar slices.

| Layer | What it does |
|---|---|
| **L1 Discover** | Seed from the authority registry, optionally query search, **gate to authoritative government domains**, quarantine the rest. Only `AUTHORITATIVE` sources are accepted ([`src/ardea/pipeline/nodes.py:38-49`](../src/ardea/pipeline/nodes.py)). |
| **L2 Extract/Ingest** | Fetch → type-route → normalise → chunk at article/section boundaries with real char offsets → persist. **Only binding (primary-law) sources are mapped**; guidance is kept as context but never cited as authority ([`src/ardea/pipeline/nodes.py:52-70`](../src/ardea/pipeline/nodes.py)). |
| **L3 Store/Score** | In-memory — each run's exports are the durable record (Postgres+pgvector deferred; [ADR-0003 amendment](adr/0003-storage-postgres-neo4j.md)). L3 is also where the **optional indicator scoring** lives: a conservative, fully-explainable heuristic aggregating accepted mappings into the RDTII 0 / 0.5 / 1 score, including inverted "Lack of…" absence indicators ([`src/ardea/domain/scoring.py:1-9,56-91`](../src/ardea/domain/scoring.py)). |
| **L4 Map+Verify** | **Pass-1 semantic filter** (cosine ≥ `0.45` OR a spec keyword appears — a recall guard) → schema-constrained LLM → **deterministic verbatim verify** → DeBERTa second opinion → route. LLM-invented out-of-set indicator codes are dropped ([`src/ardea/pipeline/nodes.py:73-127`](../src/ardea/pipeline/nodes.py) — drop logic at `nodes.py:121-122`; threshold `configs/indicators.yaml:20`). |
| **L5 Export** | Write the six submission artifacts: the 13-column official CSV (exact template) + the 20-column extended CSV, JSON (with `pillar_score`), the baseline-discrepancies error-check CSV, discovery_log, cost_estimate ([`src/ardea/pipeline/export.py:1`](../src/ardea/pipeline/export.py)). |
| **L6 Audit UI** | The trace port plugs in for LLM observability; the FastAPI backend provides the JSON API the React Audit UI consumes (the UI is served by Vite/nginx, not by FastAPI) ([`src/ardea/adapters/trace/__init__.py:4`](../src/ardea/adapters/trace/__init__.py); [`src/ardea/api/__init__.py:1`](../src/ardea/api/__init__.py)). |

**Routing** at L4 has four outcomes ([`src/ardea/domain/models.py:49-55`](../src/ardea/domain/models.py)): if a conflict is detected or the verifier explicitly disagrees → `CONFLICT`; else if confidence ≥ `0.75` → `AUTO_ACCEPT`; otherwise → `REVIEW` ([`src/ardea/pipeline/nodes.py:35,186-191`](../src/ardea/pipeline/nodes.py)). The default `NoopVerifier` abstains (returns `None`) — the deterministic verbatim match is always on regardless ([`src/ardea/adapters/verify/__init__.py:14-21`](../src/ardea/adapters/verify/__init__.py)). The design is **precision over recall**, with REVIEW/CONFLICT queues to recover borderline cases ([ADR-0006](adr/0006-citation-verification.md):24-31).

## Rubric alignment

Only figures stated **verbatim in the repo** are cited here.

| Rubric figure | Value | Source (in repo) |
|---|---|---|
| Substantive Accuracy weight | **40% of the rubric** | [`eval/__init__.py:3`](../eval/__init__.py); [ADR-0004](adr/0004-dual-indicator-taxonomy.md):17 |
| **NEW evidence** beyond the sample kit | **20 of the 40 Substantive Accuracy points** | [`data/known_provisions/SG.yaml:4-5`](../data/known_provisions/SG.yaml); [`src/ardea/domain/discovery.py:3-5`](../src/ardea/domain/discovery.py) |
| **Modular backend** ("swap the LLM or OCR engine without rewriting the core pipeline") | **15 points**, and judges actively test it | [ADR-0002](adr/0002-hexagonal-architecture.md):6-7 |
| Modularity proof as a live demo step | **15 pts** — `ARDEA_LLM=ollama …`, one env var, no code change | [`docs/runbook.md:37-38`](runbook.md) |
| Malaysia × Pillar 7 | "the **hard 20-pt economy**" | [`docs/runbook.md:29`](runbook.md) |

How ARDEA earns each — **with measured numbers** ([`docs/eval-results.md`](eval-results.md), reproduce with `make eval-all`):

- **Substantive Accuracy (40%).** Measured against the organisers' ground-truth databases across **11 economies × both pillars**: **18 of 20 cells at 100% recall** (including all three mandatory Round-1 economies and every Pillar-6 cell), **citation fidelity 100% in every cell** (the architectural invariant), **alignment 100% in 19 of 20 cells**. The two 80% cells are documented honest gaps where the gold itself is contradictory or absent (LA 7.4, MN 7.3) — faithfulness over score-chasing.
- **NEW evidence (20 of 40).** The reference-chaser surfaces provisions beyond the seeds; known-registries for all 11 economies make the NEW/KNOWN split honest; surveyed laws reuse their official Round-1 URL on rediscovery. Offline: 5 NEW of 9 SG·P6 rows. **Live dress rehearsal (full stack: Playwright + SearXNG + Gemini): SG 22 rows / 20 NEW / 40 sources · MY 8 / 3 / 45 · Timor-Leste hold-out 5 / 1 / 66 — 100% citation fidelity throughout.**
- **Timor-Leste (20-pt bonus economy).** Constitution s38 mines 7.1 = 0.5 partial; everything else ships as cited absence rows. Nothing fabricated.
- **Malaysia "error-checking" (20 pts).** A baseline-discrepancy report against the organisers' own Round-1 inventory — **34 MY findings** (e.g. the PDPA anchor cited on a university mirror), shipped as CSV + JSON + a dedicated UI tab.
- **Modularity (15).** `ARDEA_LLM=ollama python run.py --country SG --pillar 6` — commercial LLM → self-hosted Qwen2.5, one env var, no code change — **already demonstrated on tape** ([`docs/live-proof/`](live-proof/)).
- **Multilingual, proven live.** Committed Gemini runs return verified verbatim citations in the source language — 第四十条 (zh) / Статья 18 (ru) / มาตรา ๑๙ (th) — each with an `EN gloss:` note ([`docs/live-proof/`](live-proof/)).
- **Cost-efficiency.** The rubric allows a commercial API *if* there is a switchable open-source fallback ([ADR-0005](adr/0005-llm-strategy.md):6-8). Offline run = `$0.0000`; the Qwen fallback = $0 live; `cost_estimate.json` reports USD per run.

The PR template names the scored areas ARDEA tracks against: **Substantive Accuracy / Technical Resilience / Architecture** ([`.github/pull_request_template.md:17-18`](../.github/pull_request_template.md)).

> We deliberately do not quote any rubric number the repo does not state verbatim.

## Architecture decisions

The *why* behind ARDEA lives in seven accepted ADRs, indexed at [`docs/adr/`](adr/) ([`docs/adr/README.md`](adr/README.md)):

| # | Decision | The bet |
|---|---|---|
| [0001](adr/0001-language-python.md) | **Python backend, TS/React UI** | Every required capability (orchestration, crawl, OCR, embeddings, NLI, API) is Python-native; the rubric scores a *modular backend* and *cost-efficiency*, not raw throughput. |
| [0002](adr/0002-hexagonal-architecture.md) | **Hexagonal / ports & adapters** | The 15-pt modularity bet. `container.py` is the only place that selects implementations, driven by env vars — swap is demonstrable live. |
| [0003](adr/0003-storage-postgres-neo4j.md) | **Postgres source-of-truth + Neo4j projection** | Postgres is boring, permissive, exportable; the graph is an *optional* projection, so the system still ships output if Neo4j is absent (no demo fragility on the critical path). |
| [0004](adr/0004-dual-indicator-taxonomy.md) | **Dual taxonomy, default `guide`** | Materials conflict on indicator meaning; default to `guide` because judges score framework alignment against the Round 1 Database, which uses Guide numbering. |
| [0005](adr/0005-llm-strategy.md) | **One Anthropic-SDK adapter + OSS fallback** | One code path drives DeepSeek and Claude; Qwen2.5 (Apache-2.0) is the open-weight fallback via one env var — satisfies the rubric's "switchable open-source fallback" clause. |
| [0006](adr/0006-citation-verification.md) | **Architectural citation verification** | Make verbatim citation an invariant via constrained generation + deterministic verify + DeBERTa second opinion. Precision over recall. |
| [0007](adr/0007-hosting-oci-ampere-free-tier.md) | **Host on OCI Ampere A1 (Always Free)** | 4 OCPU / 24 GB arm64, free indefinitely at our scale; every image already ships arm64, and CI now builds multi-arch so a green build runs on the host. |

## Status — what is shipped and proven (as of `main` @ #119, 3 Jul 2026)

Everything below is **on `main`, green in CI (py3.11 + py3.12), and reproducible**.

- **Coverage: all 11 target economies × both pillars run offline** — SG/AU/MY + TH/CN/IN/ID/RU/LA/MN + Timor-Leste. **Deliverable 2 is packaged and committed**: `make package` → `submission/outputs/` — 22 slices, each official CSV schema-checked ([`eval/assert_schema`](../eval/)).
- **Measured accuracy committed** ([`docs/eval-results.md`](eval-results.md)): 18/20 cells 100% recall · citation fidelity 100% everywhere · alignment 100% in 19/20.
- **Live proofs committed** ([`docs/live-proof/`](live-proof/)): real Gemini multilingual runs (verified zh/ru/th citations with EN glosses) and the open-weights swap on tape (`ARDEA_LLM=ollama`, qwen2.5:7b-instruct, $0).
- **Live dress rehearsal passed** (full stack: Playwright + SearXNG + Gemini) on SG / AU / MY **plus the Timor-Leste hold-out** — 100% citation fidelity; the hardenings it exposed (Gemini output-ceiling escalation, per-chunk failure isolation, browser-first rendering for WAF portals) are merged.
- **The full pipeline**: hexagonal ports/adapters (`container.py` the only wiring point), three-tier authority gate, reference-chaser, type-routed HTML/PDF/OCR extraction with **multi-page page locators**, schema-constrained mapping, deterministic verbatim verification, calibrated confidence, Zone-3 scoring, AUTO_ACCEPT/REVIEW/CONFLICT routing, official + extended CSV + JSON + discovery/cost logs + baseline-discrepancy report.
- **The audit UI**: live-streamed pipeline view, provisions table with row filters + human-readable indicator names, click-to-source verification (PDF.js highlight / HTML anchor focus), scanned-PDF OCR side-by-side with citation highlighting and multi-page nav, baseline-check tab, run-JSON export/replay, model input/output reveal.
- **Judge-path resilience**: fresh clone → `make setup` → run in ~1 min with graceful degradation (OCR rows need the optional extra); `scripts/demo_setup.sh` = cold machine → demo-ready, 13 idempotent checks; multi-arch (amd64+arm64) images built and compose-validated in CI.

### Next (all execution, no engineering unknowns)

The ≤10-min screen recording (scanned-PDF → citation walkthrough — script ready in [`docs/demo-script.md`](demo-script.md)); the organiser-template pitch deck; submission mechanics + the guide-vs-template taxonomy Q&A with organisers; OCI A1 capacity watch before the 3 Aug live pitch (plan-B: local stack + cloudflared tunnel).

---

### The one-line claim we will stand behind

> Country in, citation-verified Pillar 6/7 mappings out — runnable by any judge with **zero keys and zero network** (`python run.py --country SG --pillar 6`), measured at **100% citation fidelity in all 20 evaluated cells and 100% recall in 18 of them**, with every exported row guaranteed to string-match its source, and the whole backend already **proven swapped to free, self-hosted open weights** with a single env var.
