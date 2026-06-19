# ARDEA demo script

A tight, timed runbook for the live demo (~5-7 min in front of the panel). The
engine must produce output **in real time** — this script keeps you on the
offline happy path (zero keys, zero network) and surfaces the differentiators
without over-claiming.

> **Read this first.** Several capabilities are **in-flight** (open PRs, not yet
> on `main`). They are flagged 🚧 throughout. Do **not** demo or claim them as
> live unless their PR has merged. Everything not flagged is shipped on `main`
> and safe to run on stage.

---

## 1. What it is (10 sec, one line)

> ARDEA is a self-hostable, hexagonal AI pipeline that automates **Zone 1
> (discover → retrieve)** and **Zone 2 (extract → map → cite)** of the RDTII
> workflow, producing **article-level, citation-verified** Pillar 6 & 7
> mappings — with **anti-hallucination enforced architecturally**, so every
> exported row is a verbatim quote relocated in its source document or it is not
> exported at all.

(Grounding: `README.md:3,5`; `src/ardea/cli.py:21`.)

---

## 2. Happy path — minute by minute (offline, zero keys)

The whole demo runs on the **offline default profile**: `stub` LLM, `hash`
embeddings, `fixture` crawler, `seed` search, `memory` store, `noop` verifier.
It needs **no services and no keys** (`docs/runbook.md:10-22`;
`src/ardea/config/settings.py:27-34`).

### 0:00 — The one command

```bash
python run.py --country SG --pillar 6
```

This is the **mandated one-command entry point** (`README.md:24`; `run.py:4`).
It finishes in well under a second. Expected stdout (verified verbatim):

```
✓ SG · Pillar 6 · taxonomy=guide · model=stub-deterministic-v1+ocr:tesseract+tax:guide
  rows=3  new_evidence=3  sources=3  cost=$0.0000  (0.00s)
  csv            -> data/outputs/SG_P6/SG_P6.csv
  json           -> data/outputs/SG_P6/SG_P6.json
  discovery_log  -> data/outputs/SG_P6/discovery_log.json
  cost_estimate  -> data/outputs/SG_P6/cost_estimate.json
```

Say out loud: *"No API key, no network, `cost=$0.0000` — fully reproducible for a
judge on a fresh clone."* (Inputs are forgiving: `--country Singapore`, `sg`, or
a typo all resolve — `README.md:27`.)

Outputs land in `data/outputs/SG_P6/` — exactly **four files**, each aimed at a
different judge (`src/ardea/pipeline/export.py:4-7`; `README.md:39-45`).

### 1:00 — The CSV (policy judge): verbatim-verified rows

```bash
open data/outputs/SG_P6/SG_P6.csv      # or cat it
```

This is the **policy judge** artifact: the exact official 13-column submission
template (`Economy … Notes`), reviewable row-by-row in Excel
(`README.md:41`; `src/ardea/domain/models.py:154-168`). Point the panel at the
live **`Verbatim Snippet`** cell on the Section 26 / **P6-I1** row (it begins
`—(1) An organisation shall not transfer any personal data…`, tag **NEW**,
source `https://sso.agc.gov.sg/`). Read it straight off the screen — don't
paraphrase it; the whole thesis is that the cell *is* the source text.

Say: *"Every one of these snippets is guaranteed to string-match its source
document — or the row never gets exported."* (`README.md:46,73`.) Note the
`Notes` column reads `queued_for_review` — these rows were routed to the REVIEW
queue (confidence below the 0.75 auto-accept bar), which is honest precision-
over-recall behaviour (`src/ardea/pipeline/runner.py:21-24`;
`src/ardea/pipeline/nodes.py:35`).

### 2:00 — discovery_log.json (autonomous discovery + authority gate)

```bash
cat data/outputs/SG_P6/discovery_log.json
```

Every source ARDEA saw, plus the **authority-gate judgment** on each
(`README.md:43`; `src/ardea/pipeline/nodes.py:38-49`). Point at the three SG
government domains, all `"authority_status": "authoritative"`:

- `sso.agc.gov.sg` — `binding: binding` → primary law, **gets mapped**
- `www.pdpc.gov.sg`, `www.csa.gov.sg` — `binding: guidance` → kept as context,
  **never cited as authority**

Say: *"Only binding primary law is mapped; guidance is retained but never cited.
Non-government domains would show up here `quarantined`."*
(`src/ardea/pipeline/nodes.py:52-70`; `src/ardea/adapters/authority.py:39-67`.)

### 3:00 — NEW count + cost_estimate.json

```bash
cat data/outputs/SG_P6/cost_estimate.json
```

Two numbers to land:

- **NEW count** — `new_evidence=3` in stdout / `new_evidence_count` in
  `SG_P6.json`. A provision is **NEW** if ARDEA surfaced it independently of the
  sample kit. *"NEW evidence beyond the sample kit is **worth 20 of the 40
  Substantive Accuracy points**."* (verbatim figure —
  `data/known_provisions/SG.yaml:4-5`; `src/ardea/domain/discovery.py:3-5,47-50`.)
  **Be candid if asked:** the SG "known" registry is intentionally empty today
  (`data/known_provisions/SG.yaml:13`, an acknowledged open item), so right now
  *every* find tags NEW. Frame it as *"the NEW/KNOWN machinery is live; we
  populate the known list from the organizers' sample kit"* — don't imply the
  current 3/3 is discovery beyond a populated baseline.
- **Cost** — `"usd": 0.0`, with real `input_tokens` / `output_tokens` accounting.
  *"Token + USD accounting per run; the rubric rewards cost-efficiency, and we
  measure it."* (`README.md:44`; `docs/adr/0005-llm-strategy.md:6-8`.)

Optional one-liner: the `SG_P6.json` is the **technical judge** artifact — keys
`economy, pillar, taxonomy_profile, model_version, new_evidence_count,
provisions` (`src/ardea/pipeline/export.py:28-50`).

---

## 3. The differentiator beats (pick 2-3 by time)

### Beat A — Anti-hallucination: a paraphrase gets rejected

The check is a **deterministic verbatim string-match, no LLM** — it relocates
the model's quote in the real source text (tolerant of whitespace, smart quotes,
en/em dashes — never of paraphrase) and rejects anything it cannot find
(`src/ardea/domain/verification.py:1-12,77-90`;
`docs/adr/0006-citation-verification.md:10-22`).

Live, in a REPL (using the venv's Python). The signature is
`verify_excerpt(excerpt, source)` — **quote first, source second**
(`src/ardea/domain/verification.py:77`):

```python
from ardea.domain.verification import verify_excerpt

src = ("An organisation shall not transfer any personal data to a country or "
       "territory outside Singapore except in accordance with requirements "
       "prescribed under this Act.")

# 1) Exact quote -> PASS (the only thing the exporter allows)
verify_excerpt("shall not transfer any personal data", src).ok            # True

# 2) Paraphrase -> REJECTED (this row would never be exported)
verify_excerpt("organisations are not allowed to send data abroad", src).ok  # False

# 3) The classic OCR distortion: "shall not transfer" read as "shall transfer"
verify_excerpt("shall transfer any personal data", src).ok               # False
```

(Outcomes `True / False / False` verified against the venv.) Say: *"A prompt that
says 'quote exactly' is not a guarantee. This is. On a failed check the mapping
is marked **REJECTED** and dropped — REJECTED rows are never exported."*
(`src/ardea/pipeline/nodes.py:162-169`; `src/ardea/pipeline/runner.py:72-73`.)
Beat #3 is the exact OCR case the README calls out — *`"shall not transfer"` →
`"shall transfer"`* (`README.md:73`; `docs/adr/0006-citation-verification.md:24-31`).
This REPL is the offline, reproducible proof of the OCR-distortion catch; the
full scanned-PDF → OCR → citation walkthrough is the runbook video
(`docs/runbook.md:33-36`).

### Beat B — Modularity swap: one env var (15 pts)

> *"The rubric awards **15 points** for a modular backend — swap the LLM or OCR
> engine without rewriting the core pipeline — and judges actively test it."*
> (`docs/adr/0002-hexagonal-architecture.md:6-7`.)

```bash
ARDEA_LLM=ollama python run.py --country SG --pillar 6   # Qwen2.5-7B, self-hosted
```

One env var, **no code change** — commercial LLM → self-hosted open weights
(`README.md:54-57`; `docs/runbook.md:37-38`). The composition root
`src/ardea/container.py` is the *only* place that picks an implementation
(`src/ardea/container.py:1-6`).

> **Stage note:** this needs a local Ollama server on `localhost:11434` with
> `qwen2.5:7b-instruct` pulled (`configs/models.yaml:57-63`). If it is not
> running, **do not block** — make the modularity point with a swap that is
> *always offline*: `--taxonomy guide` vs `--taxonomy template` (both run with
> zero keys and change real behaviour), or narrate the offline/live profile
> table at `docs/runbook.md:10-17`. The LLM swap to `deepseek`/`anthropic`/
> `ollama` is a **live** path (key or local server required) — see Plan B.

### Beat C — NEW-evidence discovery

Re-anchor on `discovery_log.json` + the **NEW** tags in the CSV: an authority
gate whitelists government domains and (🚧 in-flight) a reference-chaser follows
citations to amending acts / subsidiary regs to surface evidence beyond the
sample kit (`README.md:74`). On `main` today, discovery is **seed + search +
authority gate + NEW/KNOWN tagging** — already enough to show all three SG rows
tagged **NEW** and to make the 20-of-40-points argument
(`src/ardea/domain/discovery.py:47-50`).

> 🚧 **In-flight — do not claim as live:** autonomous portal navigation /
> ReAct multi-hop reference-chasing is **PR #2** (`feat/discovery-agent`), not on
> `main` (`main` calls it "roadmap step 6" in `src/ardea/pipeline/nodes.py:3-5`).
> Say "the authority gate and NEW/KNOWN tagging you just saw," not "it
> autonomously crawled portals."

### Beat D — Audit UI (FastAPI backend + React shell)

```bash
make api    # FastAPI JSON API, uvicorn on :8000  (L6 audit backend)
make ui     # React dev server -> http://localhost:5173
```

On `main` this serves the **Audit UI shell** (`ARDEA · Audit UI`) backed by the
L6 FastAPI API the React app calls (`README.md:67-70`; `src/ardea/api/__init__.py:1`;
`Makefile:60-73`). The UI is served by Vite/nginx; FastAPI provides the JSON API
it consumes.

> 🚧 **In-flight — do not claim as live:** the **PDF.js side-by-side
> verbatim-snippet highlighting** view is **PR #6** (`feat/pdfjs-audit-view`) and
> is **not on `main`** (no `ui/src/PdfAuditView.tsx`, no `pdfjs-dist` dep). If
> PR #6 has **not** merged, demo the UI shell + the backend serving the run, and
> describe the side-by-side view as "shipping next" — do **not** open a PDF
> highlight pane that does not exist.

---

## 4. Plan B — if a live service misbehaves

The whole point of the offline profile: **drop the env var back to its offline
value and the run still completes and exports** (`docs/runbook.md:39-41`).

| If this breaks on stage | Drop back to | Result |
|---|---|---|
| `ARDEA_LLM=ollama` (no Ollama server) | remove the var (defaults to `stub`) | deterministic run, `cost=$0.0000` |
| `ARDEA_LLM=deepseek` / `anthropic` (key/network) | remove the var | offline stub run |
| `ARDEA_SEARCH=searxng` | remove the var (defaults to `seed`) | seed discovery only |
| `ARDEA_CRAWLER=playwright` | remove the var (defaults to `fixture`) | bundled fixtures |
| `make up` infra (postgres/neo4j) down | don't set `ARDEA_STORE` (defaults to `memory`) | in-memory store |
| `make api` / `make ui` won't start | skip the UI beat | fall back to the CSV/JSON files |

The universal reset is simply the bare command from §2:

```bash
python run.py --country SG --pillar 6
```

If even that hiccups, you already produced `data/outputs/SG_P6/` — open the
**pre-generated CSV/JSON** and narrate from the files.

> **Common error → fix** (`docs/runbook.md`): `No fixture registered for URL` →
> you're on the offline crawler for a URL with no fixture; stay offline with a
> seeded country (SG) or switch to `ARDEA_CRAWLER=playwright`. `LLM adapter … is
> not wired yet` → the `ARDEA_LLM` profile has no adapter (e.g. `vllm`); use
> `stub`, `deepseek`, `anthropic`, or `ollama`.

---

## 5. Pre-flight checklist

Run these **before** you walk on stage.

```bash
# 1. Environment installs and imports (uv venv + extras)
make setup                     # or: pip install -e ".[dev,extract,eval,llm]"

# 2. Green gate (lint + format-check + typecheck + offline tests)
make ci

# 3. Dry-run the EXACT demo command to a scratch dir; confirm 4 files + $0.0000
python run.py --country SG --pillar 6 --out /tmp/ardea_preflight
ls /tmp/ardea_preflight/SG_P6        # SG_P6.csv  SG_P6.json  discovery_log.json  cost_estimate.json

# 4. Sanity-check the official CSV schema (13 columns + >=1 data row)
python -m eval.assert_schema /tmp/ardea_preflight/SG_P6/SG_P6.csv
```

> **Not offline:** `make eval` is **not** part of the zero-keys path — it needs
> the organizers' Round 1 Database (`samples/…xlsx`, gitignored and absent from a
> fresh clone) and will raise `FileNotFoundError` without it
> (`eval/run.py`; `.gitignore`). Run it only where that workbook is present, and
> keep it off the on-stage critical path.

Checklist to tick:

- [ ] `python run.py --country SG --pillar 6` prints `cost=$0.0000` and writes 4 files.
- [ ] `make ci` is green (`lint fmt-check typecheck test` — `Makefile:80-81`).
- [ ] Terminal font is large; `data/outputs/SG_P6/SG_P6.csv` opens cleanly in your viewer.
- [ ] You know the **verbatim** numbers cold: **15 pts** modularity, **20 of 40**
      Substantive Accuracy points for NEW evidence, **40%** Substantive Accuracy.
- [ ] Decide whether Beat B's `ARDEA_LLM=ollama` is live: **only** if an Ollama
      server is up with `qwen2.5:7b-instruct`; otherwise use the offline
      `--taxonomy` swap.
- [ ] Decide whether Beat D's **PDF.js view** is live: **only** if PR #6 has merged
      to `main`; otherwise demo the UI shell + backend and describe the view as next.
- [ ] Do **not** narrate any 🚧 in-flight capability (PRs #2–#6) as shipped:
      reference-chaser (#2), OCI hosting (#3), installable DeBERTa verifier (#4),
      Neo4j graph projection (#5), PDF.js audit view (#6).

> **Safe-to-claim-live set** (all on `main`): the hexagonal pipeline + SG Pillar 6
> slice, the verbatim anti-hallucination check, the authority gate + NEW/KNOWN
> tagging, the four reviewer-targeted outputs, the **offline** `--taxonomy
> guide`/`template` swap, the dual taxonomy, and the Audit UI shell + FastAPI
> API. The one-env-var **LLM** swap is genuinely modular, but only `stub` runs
> offline — `deepseek`/`anthropic` need a key + network and `ollama` needs a
> local server (see Plan B).

---

### Appendix — full flag surface (only if a judge asks)

```bash
python run.py -c Singapore -p 6 --taxonomy template --llm stub --out data/outputs
```

`--country/-c` (required), `--pillar/-p` (6 or 7, default 6), `--taxonomy`
(`guide` | `template`, default `guide`), `--llm` (override profile), `--out`
(default `data/outputs`). Unknown country or an invalid pillar exits with code 2
(`src/ardea/cli.py:25-42`).
