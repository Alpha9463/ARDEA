# ARDEA — State of Play

> **Canonical baseline. Read this first.** Any agent session — even with zero memory or
> context — should be able to read this file and immediately know what ARDEA is, what is
> *shipped and verified* vs *claimed*, and the highest-value next task to maximise the
> ESCAP hackathon score. This is a **living** document: re-verify before trusting it
> (prior analyses go stale fast), and update it when the ground truth moves.
>
> _Last verified: 2026-06-24 against `main` @ `31aa19b`. Re-run the commands in each
> section to refresh._

## Orientation

ARDEA is the **ESCAP × KMITL Global Hackathon** submission: a self-hostable AI pipeline that
turns *country in* → **article-level, citation-verified RDTII Pillar 6 & 7 mappings out**, with
anti-hallucination enforced architecturally (schema-constrained generation + a deterministic
verbatim string-match that rejects any unverifiable citation before export). The goal is to **win**.

One command, fully offline, zero keys, zero network:

```bash
python run.py --country SG --pillar 6
```

Code lives in `src/ardea/` (hexagonal: pure `domain/` core, `ports/` Protocols, `adapters/`
implementations, `pipeline/` L1–L6 orchestration, `container.py` the only wiring point). Config
in `configs/` (`indicators.yaml`, `authorities.yaml`, `models.yaml`). Docs in `docs/` (`pitch.md`
is the judging narrative; `architecture.md` the map; `adr/` the *why*; `rdtii-stack-gap-analysis.md`
the methodology gap backlog). UI in `ui/` (React/Vite). Eval harness in `eval/`.

---

## 1. Rubric scorecard

Only rubric figures **stated verbatim in the repo** are cited (per `docs/pitch.md` "Rubric
alignment", which deliberately quotes no number the repo doesn't state). Two judge personas:
**policy judge** (13-column official CSV, `<C>_P<n>.csv`) and **technical judge** (JSON +
20-column extended CSV, `<C>_P<n>_extended.csv`). Verdicts are grounded in file:line or a
re-runnable command — not vibes.

| Rubric area (weight) | State | Justification (grounded) | Concrete gap | Best-in-class would be |
|---|---|---|---|---|
| **Substantive Accuracy — extraction & mapping** (part of 40%) | **Strong** | Deterministic verbatim gate is real and load-bearing: `domain/verification.py` relocates the quoted excerpt in source text, rejects paraphrase, requires `MIN_EXCERPT_CHARS=12`; a failed check → `REJECTED`, never exported (`pipeline/nodes.py`, `runner.py`). 205 unit/integ tests pass offline. | Coverage detection (horizontal/sectoral) *exists* (`adapters/llm/__init__.py:_classify_scope`, issue #47) but resolves to **`unknown` on every row** of the canonical offline SG run — the SG PDPA fixtures don't trip the horizontal/sector regex, so the Coverage column ships empty and scoring falls back to a default "personal/horizontal → 1.0" assumption (verify: `SG_P6.json` `pillar_score.indicators[].coverage`). | Coverage populated from real LLM scope-detection on live text; indicator rubrics audited 1:1 vs the published spec (#48). |
| **Substantive Accuracy — NEW evidence** (**20 of the 40**, per `pitch.md` "Rubric alignment" → `data/known_provisions/SG.yaml`, `domain/discovery.py`) | **Partial→Improving** | NEW/KNOWN split is *real*, not against an empty list: all three registries are populated (`data/known_provisions/{SG,AU,MY}.yaml`) from the Round 1 Database; reference-chaser surfaces the PDPA Transfer Regs beyond seeds. Live: SG P6 `new_evidence=3` of `rows=6`. **URL reuse now works offline** — each registry carries a law-level `known_laws:` block of official source URLs (SSO / legislation.gov.au / lom.agc.gov.my), read by `load_known_provisions` and surfaced via `urls_for` → `runner` `source_urls`; a rediscovered law cites its canonical gov URL on every slice (#41, URL half). | The URL form matches the crawler's canonical scheme so reuse **dedupes** instead of double-listing. **Law-level KNOWN now reconciled to the full Round-1 baseline** (#41, reconciliation half): the `known_laws:` mirrors cover every P6/P7 statute the DB surveys that has a canonical portal URL (no longer a hand-picked subset), guarded by `tests/integration/test_known_baseline_reconciliation.py` (no-phantom + completeness, skips when `Database/` absent). Article-level NEW/KNOWN is intentionally unchanged — a new article of a surveyed law is NEW per the RDTII worked example (`rdtii-workflow.md:302`). | Article-level KNOWN completeness is still bounded by the DB's law-level granularity (no section column), so a *provided* article without a curated `provisions:` entry can still read as NEW on a live run. |
| **Technical Resilience** (30%) | **Strong** | Offline-safe defaults run with no keys/network (stub LLM, hash embed, fixture crawler, seed search, memory store — `config/settings.py`). Calibrated confidence (`domain/confidence.py`, issue #36) is genuinely derived, not the self-report: live SG P6 row `confidence=0.686` vs `self_reported_confidence=0.66`. Graceful degradation: missing signals contribute neutral log-odds; verbatim failure → hard 0.0. OpenAI-compatible + Gemini fallback adapters exist (#37). | `make eval` **cannot run on this machine or a bare clone** — it needs the organizers' Round 1 workbook under `samples/` (gitignored, **absent**). So precision/recall/citation-fidelity are *asserted, not measured here*. No live dress rehearsal yet (#43). | A measured eval report (`eval/report.md`) committed from a machine that has the workbook; a recorded live run on a hold-out economy. |
| **Architecture / Modular backend** (**15 pts**, judges actively test the LLM swap — `pitch.md` → ADR-0002, `runbook.md`) | **Strong** | Genuine hexagonal: pure `domain/` depends on nothing; every external concern is a `typing.Protocol` port; `container.py` is the sole wiring point, driven by `ARDEA_*` env vars. LLM/OCR/store/embed/crawler/search/verifier/graph all swappable by env var. `mypy src` clean in CI. | The headline swap `ARDEA_LLM=ollama` is **not exercised in CI or any committed run** — modularity is structurally real but the *live demo step* is unrehearsed (overlaps #43). | A recorded `ARDEA_LLM=ollama …` (or `gemini`) run showing identical pipeline, different model id in output — the 15-pt proof on tape. |
| **Cost-efficiency** | **Strong** | Offline run reports `cost=$0.0000`; `cost_estimate.json` does real token×USD accounting from `configs/models.yaml` `cost_per_mtok` (DeepSeek $0.27/$1.10, Gemini-flash $0.10/$0.40, stub $0/$0). Cheap commercial default + free self-hosted fallback satisfies the rubric's "switchable open-source fallback" clause (ADR-0005). | No measured cost figure from a *real* end-to-end run is committed (only the $0 offline number). | A committed `cost_estimate.json` from a real DeepSeek/Gemini run, so the cost claim is evidenced not asserted. |

### Pitch claims the code does *not* currently back up (credibility risk with the technical judge)

`docs/pitch.md` is **stale** in three verifiable places — fix before it's read against live output:

| Pitch claim | Reality (verified) |
|---|---|
| "It produces **four files**" (`pitch.md:44`); the four-file table | **Five** files now: `SG_P6.csv`, `SG_P6.json`, `SG_P6_extended.csv`, `discovery_log.json`, `cost_estimate.json`. The 20-col extended CSV is unmentioned. |
| "`rows=5  new_evidence=4  sources=6`" terminal output (`pitch.md:39`) | Live SG P6 is now `rows=6  new_evidence=3  sources=13`. The exact transcript is wrong. |
| "Populating AU/MY is the remaining step" (`pitch.md:77`) | **Done** — `data/known_provisions/{AU,MY}.yaml` are populated; all six slices run. |
| Pitch never mentions **Zone-3 scoring**, **calibrated confidence**, **relevance gate**, **flag-for-review**, **P6-I5 TAPED commitments** | All shipped (see §4 "recently closed"). The pitch *undersells* the current system — these are points-bearing and should be in the narrative. |

---

## 2. Coverage matrix (economy × pillar)

Live numbers — re-run to refresh:

```bash
for cc in SG AU MY; do for p in 6 7; do python run.py --country $cc --pillar $p; done; done
```

| Slice | rows | new_evidence | sources | Known-provisions registry | Commitments (P6-I5) |
|---|---|---|---|---|---|
| **SG × P6** | 6 | 3 | 13 | ✅ `SG.yaml` (42 ln) | ✅ `SG.yaml` (37 ln) |
| **SG × P7** | 6 | 5 | 13 | ✅ | ✅ |
| **AU × P6** | 3 | 1 | 8 | ✅ `AU.yaml` (50 ln) | ✅ `AU.yaml` (33 ln) |
| **AU × P7** | 2 | 2 | 8 | ✅ | ✅ |
| **MY × P6** | 5 | 1 | 9 | ✅ `MY.yaml` (40 ln) | ✅ `MY.yaml` (32 ln) |
| **MY × P7** | 7 | 3 | 9 | ✅ | ✅ |

All six slices run offline and export. **AU has the thinnest yield** (5 rows total across both
pillars) — the AU fixtures/corpus are the weakest, so AU is the most likely live-demo embarrassment
and the best target for corpus enrichment. MY × P7 is the "hard 20-pt economy" per `runbook.md:30`
and currently the richest slice (7 rows). Registries are populated **and now carry official source
URLs** (`known_laws:` blocks) reused on rediscovery offline, now reconciled to the full Round-1
P6/P7 baseline and guarded by a no-phantom + completeness test (#41, done).

> ⚠️ **Offline-stub caveat:** these counts come from the deterministic stub LLM + fixture corpus.
> They prove the *pipeline* end-to-end; they are **not** a measure of real-world recall. Real recall
> needs a live LLM + live crawl measured against the Round 1 DB (`make eval`), which can't run here.

---

## 3. What's missing to win (prioritized)

Effort: **S** < 1 day · **M** 1–3 days · **L** > 3 days. Impact is the rubric block it moves.
The biggest unrealised points are in **Substantive Accuracy (40%)** — weight accordingly.

| # | Gap | Rubric impact | Effort | Blocked on | Issue |
|---|---|---|---|---|---|
| 1 | **Live dress-rehearsal + OCI A1 provisioning** — no end-to-end real run has been done; demo-day fragility is the single biggest *non-code* risk. | All (a failed demo zeroes everything) | M | Cloud creds / network | **#43** (P0) |
| 2 | **Scanned-PDF → citation screen recording** (required deliverable DL-08). OCR pipeline exists but `pytesseract`/`PIL` aren't installed here (3 OCR tests skip) — unrecorded. | Technical Resilience + a *required deliverable* | M | OCR extras install, a scanned fixture | **#42** (P0) |
| 3 | **NEW/KNOWN baseline + Round-1 URL reuse** — ✅ *URL reuse shipped offline* (`known_laws:` blocks + loader wiring; rediscovered laws cite official gov URLs, dedup-clean). ✅ *Law-level KNOWN reconciled to the full Round-1 baseline* — mirrors cover every P6/P7 surveyed statute with a portal URL, enforced by a no-phantom + completeness guard test. Remaining is only the inherent article-level limit (the DB has no section column). | **Substantive Accuracy — the 20-pt NEW differentiator** | — | — | **#41** (P0, **done**) |
| 4 | **Coverage detection is empty on real rows** — Coverage column ships `unknown`; scoring leans on a default. Audit each P6/P7 indicator rubric (polarity + levels, esp. 7.4 four-level, 7.3 min-vs-max) vs the published spec. | Substantive Accuracy (scoring correctness) | M | RDTII 2.1 spec | **#48** (P2) |
| 5 | **Score-0 / absence rows should cite a general law** (enabling power ≠ measure) — methodology requires absence rows name the governing law, not a blank. | Substantive Accuracy | S–M | — | **#49** (P2) |
| 6 | **Non-English + foreign-calendar dates (B.E.)** for the final round — `last_amended` is passive metadata; no B.E.→CE, no translation. | Substantive Accuracy (final round) | M–L | — | **#51** (P2) |
| 7 | ~~**LLM fallback hardening**~~ — **DONE (#56).** `close()` lifecycle through the LLM wrapper chain (released in the runner's cleanup like the crawler) + container-default `default_should_fallback` predicate: provider/transport errors re-route, programming errors (`TypeError`/`AttributeError`/`NameError`) surface. | Technical Resilience | — | — | **#56** (done) |
| 8 | **Multi-law / multi-URL per provision** — one row = one `law_number` + one `source_url`; can't represent Act→Decree→Rule or URL1..URL5; reference-chased amendments aren't joined back. | Substantive Accuracy | M–L | — | _untracked_ — see `rdtii-stack-gap-analysis.md §(2)b_ |
| 9 | **Fix stale `pitch.md`** (4→5 files, wrong transcript, AU/MY "remaining", missing scoring/confidence/commitments narrative). Cheap, high-credibility-return. | Cross-cutting (judge trust) | S | — | _untracked — propose new issue_ |
| 10 | ~~**Demo optics: every regulatory row is `Flag for Review = Yes`**~~ — **DONE (#70).** `Flag for Review` is now scoped to genuine legal-ambiguity (conflict / out-of-scope carve-out / OCR garble); the below-auto-accept routing signal moved to a separate `needs_verification` column (extended CSV + JSON only, official CSV untouched). Clean SG P6 run now flags 0/8 rows instead of all. | Substantive Accuracy (optics) | — | — | **#70** (done) |

> **Newly-surfaced, untracked gaps (#8–#10)** are not yet GitHub issues. Consider filing them.

---

## 4. House rules for agents (landmines — don't repeat these)

**Full local CI gate** (run before every PR — CI lints `src/tests/eval`, **not** `scripts/`):

```bash
source .venv/bin/activate \
  && ruff format src tests eval \
  && ruff check src tests eval \
  && mypy src \
  && pytest -m "not live" -q
```

Verified-clean baseline (2026-06-24): ruff format/check clean · pytest **205 passed, 8 skipped**.

- **mypy shows exactly ONE pre-existing error** (`anthropic_sdk.py:57`, an SDK overload note) **only**
  when the local venv has the `anthropic` extra installed; **CI is clean**. Add **no NEW** mypy errors.
- **The 8 skipped tests are environmental, not failures**: OCR tests skip because `pytesseract`/`PIL`
  aren't installed locally; one skips because the official template `.xlsx` is an untracked organiser
  file. Don't "fix" them by deleting them.
- **The offline hash embedder produces NOISY cosines** that occasionally cross the `0.45` threshold and
  trip the semantic floor-gate — do **NOT** assert full `_rank_candidates` admission offline; test the
  keyword layer (see `tests/unit/test_misinterpretation_traps.py`).
- **`confidence` is CALIBRATED / evidence-derived** (`domain/confidence.py`, issue #36) — a log-linear
  opinion pool over relevance/NLI/semantic/keyword signals, **NOT** the LLM self-report
  (`self_reported_confidence` is a separate, down-weighted field). Don't conflate them.
- **`make eval` needs the organizers' Round 1 workbook** at `samples/ESCAP-RDTII-2.1_ Round 1
  Database.xlsx` (gitignored, **absent on a bare clone and on this machine**). Eval claims can't be
  verified here — say so plainly rather than asserting recall numbers.
- **Coverage is `unknown` in the offline run** — the detector (`adapters/llm/__init__.py:_classify_scope`,
  #47) is real and tested, but the SG/AU/MY fixtures don't trip its regex, so don't read the offline
  Coverage column as evidence the detector is broken; it's the fixtures.
- **Real Gemini run:** `uv pip install google-genai` then
  `ARDEA_LLM=gemini ARDEA_LLM_MODEL=gemini-2.5-flash python run.py ...` — **you must set
  `ARDEA_LLM_MODEL`** or `.env`'s `ARDEA_LLM_MODEL=deepseek-chat` leaks to Gemini. The `.env`
  ANTHROPIC/DeepSeek key is invalid (401); the **Gemini key works**.
- **Two CSVs ship**, not one: `<C>_P<n>.csv` = 13-col **official** template (policy judge),
  `<C>_P<n>_extended.csv` = 20-col **extended** (technical judge). Don't break the official column
  order/count in `domain/models.py:OFFICIAL_COLUMNS` — it must match the submission template exactly.
- **Git convention:** branch off `main`, **never commit to main**; open a PR; end commit messages with
  `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>` and PR bodies with the Claude Code footer;
  squash + delete branch is the merge convention; **ASK before merging**.

---

## 5. Verified-shipped inventory (don't re-build these)

Recently closed and confirmed in code (git `31aa19b…94cdf7d`):

| Capability | Where | Issue |
|---|---|---|
| Calibrated, evidence-derived confidence | `domain/confidence.py` | #36 |
| Zone-3 scoring **wired into runner** (per-indicator 0/0.5/1, weighted `pillar_score`, `rdtii_score` per row) | `pipeline/runner.py:_score_pillar`, `domain/scoring.py` | — |
| P6-I5 (TAPED binding cross-border commitments) — cited + scored, not blank | `domain/commitments.py`, `data/commitments/*.yaml` | #44 |
| Relevance gate separate from confidence + government-data carve-out | `domain/relevance.py` | — |
| `flag_for_review` first-class boolean | `domain/models.py:OutputRow` | — |
| 13-col official + 20-col extended CSV | `domain/models.py:OFFICIAL_COLUMNS/OUTPUT_COLUMNS` | #40 |
| Sectoral coverage detector + misinterpretation-trap fixtures | `adapters/llm/__init__.py`, `tests/unit/test_misinterpretation_traps.py` | #47, #45 |
| Pinpoint page locators (char-offset → page) | `adapters/extract` | #46 |
| OpenAI-compatible + Gemini fallback adapters | `adapters/llm/{openai_compatible,gemini}.py` | #37 |
| True OCR character-error-rate vs ground-truth | `adapters/ocr` | #38 |
| Raw-provision input mode (paste a clause, skip discovery) | `cli.py` | #50 |
| Reference-chaser, authority gate, DeBERTa verifier, Neo4j graph, PDF.js audit view | per `pitch.md` "Shipped on main" | PRs #2–#6 |
