# ARDEA — Autonomous Regulatory Discovery & Evidence Analyser

> Give it a country, get back **article-level, citation-verified RDTII Pillar 6 & 7 mappings** — discovered autonomously, every claim traceable to verbatim source text.

ARDEA is a self-hostable AI pipeline for the UN/ESCAP × KMITL **Global Hackathon on Using AI for Digital Trade Regulatory Analysis**. It automates **Zone 1 (discover → retrieve)** and **Zone 2 (extract → map → cite)** of the RDTII data-collection workflow, with anti-hallucination enforced **architecturally** (schema-constrained generation + a deterministic verbatim string-match that rejects any unverifiable citation before export).

[![CI](https://github.com/Alpha9463/ARDEA/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)

**Mandatory scope:** Pillar 6 (Cross-border Data Flows) · Pillar 7 (Domestic Data Protection).
**Economies covered (offline, zero-key):** Singapore · Australia · Malaysia (Round 1) + Thailand · China · India · Indonesia · Russian Federation · Lao PDR · Mongolia · **Timor-Leste** (final round; TL is the 20-pt bonus economy — constitutional guarantee mined, honest cited absence rows, nothing fabricated).

---

## Quick Start

> A reviewer with basic Python should be able to run this in under 10 minutes with the steps below — **no API keys, no network**. Requires **Python 3.11+**.

```bash
git clone https://github.com/Alpha9463/ARDEA.git && cd ARDEA
make setup            # creates .venv and installs dev + light runtime deps (uv)
python run.py --country SG --pillar 6
```

> No `uv`? `python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev,extract,eval,llm]"`
> (Windows: activate with `.venv\Scripts\activate`).
>
> ⚠️ Install extras **selectively** as above. `make setup-all` / `pip install -e ".[all]"` currently
> fails at the dependency resolver on the `gemini` extra (google-genai needs pydantic ≥ 2.12.5, which
> conflicts with the pinned 2.9.2); this is a deliberately deferred pin. The pre-built `.venv` already
> has a working Gemini path.

Works **offline out of the box** (deterministic stub LLM + bundled fixture), so a reviewer can run it with zero API keys. Inputs are forgiving — `--country Singapore`, `sg`, or even a typo all resolve. `cp .env.example .env` only if you want a live LLM/crawl.

For a **live** run, set the profiles in `.env` (DeepSeek is the cheap default; Claude for accuracy; Qwen2.5 via Ollama as the open-weight fallback) and:

```bash
ARDEA_LLM=deepseek ARDEA_SEARCH=searxng ARDEA_CRAWLER=playwright python run.py --country SG --pillar 6
```

### Demo-day bootstrap (one command)

```bash
bash scripts/demo_setup.sh          # install + verify EVERYTHING (idempotent — doubles as a pre-flight check)
bash scripts/demo_setup.sh --serve  # ...then launch the website (API :8000 + UI :5173)
```

Installs/verifies: uv · tesseract · node · **Ollama + qwen2.5:7b-instruct** · **Docker + SearXNG** · **Playwright Chromium** · the venv · a zero-key engine smoke run — and prints the exact commands for the offline demo, the OSS swap, the live crawl, and the website.

### Live multilingual proof (committed)

Real `gemini-2.5-flash` runs over the ORIGINAL Chinese / Russian / Thai statutes are
committed under [`docs/live-proof/`](docs/live-proof/) — verbatim non-Latin citations
(第四十条 · Статья 18 · มาตรา ๑๙), each gate-verified and carrying an `EN gloss:` note,
with measured token/US$ costs. See that folder's README to reproduce.

### Live portal crawl (SG / AU / MY)

The live discovery path navigates the **real** government portals — `sso.agc.gov.sg`, `legislation.gov.au`, `lom.agc.gov.my` — with a headless browser, retrieves the full statutes, and reference-chases amending/subsidiary law. The crawler honours `robots.txt`, identifies itself with a descriptive User-Agent (`ARDEABot`), and rate-limits per host; the crawl is bounded by `ARDEA_DISCOVERY_MAX_*`.

```bash
pip install -e ".[extract,crawl,ocr]"
playwright install --with-deps chromium
docker compose -f infra/docker-compose.yml up -d searxng   # JSON API metasearch

cp .env.live.example .env                                  # live adapter profile
ARDEA_CRAWLER=playwright ARDEA_SEARCH=searxng SEARXNG_URL=http://localhost:8888 \
  python scripts/live_smoke.py --countries SG,AU,MY --pillar 6
```

This is a **manual / demo-day** check, not a CI gate: live portals change, rate-limit and render with JavaScript, so the run is non-deterministic. The offline fixtures keep the deterministic test suite green; this proves the same pipeline runs end-to-end against the real sources. `live_smoke.py` exits non-zero unless every economy yields citation-verified rows.

## Outputs

Written to `data/outputs/<COUNTRY>_P<n>/`:

| File | For |
|---|---|
| `SG_P6.csv` | Policy judge — exact 13-column official template, reviewable row-by-row in Excel |
| `SG_P6_extended.csv` | Technical judge — 20-column superset (coverage, sector, scores, flags) |
| `SG_P6.json` | Technical judge — provisions + run metadata |
| `discovery_log.json` | Every source seen and how the authority gate judged it |
| `cost_estimate.json` | Token + USD accounting for the run |

Every row carries a **verbatim snippet** that is guaranteed to string-match its source document (or it is not exported).

## Pinned versions

All dependencies are pinned in [`pyproject.toml`](pyproject.toml) (no `latest`). Default models: dev/test → DeepSeek `deepseek-chat`; accuracy → Claude `claude-haiku-4-5-20251001` / `claude-sonnet-4-6`; open-weight fallback → `qwen2.5:7b-instruct`. OCR → Tesseract 5 (PaddleOCR optional). See [`configs/models.yaml`](configs/models.yaml).

## Open-source fallback (commercial API used)

The LLM layer is **three interchangeable adapters** behind one port: an Anthropic-SDK adapter (Claude *and* DeepSeek, via a `base_url` override), a Gemini adapter, and an OpenAI-compatible adapter (Ollama / vLLM / llama.cpp / LM Studio). Switch backend with a single env var — no code change:

```bash
# Requires a local Ollama first: `ollama serve` then `ollama pull qwen2.5:7b-instruct`.
# Without it the run exits with a one-line "cannot reach the self-hosted LLM" message (never a traceback).
ARDEA_LLM=ollama python run.py --country SG --pillar 6   # Qwen2.5-7B, fully self-hosted
```

An unknown `ARDEA_LLM` value fails fast and lists the valid profiles (`stub`, `deepseek`, `deepseek-reasoner`, `anthropic`, `anthropic-sonnet`, `anthropic-opus`, `ollama`, `vllm`, `gemini`) rather than silently running the offline stub.

**Automatic commercial→self-hosted failover.** Set `ARDEA_LLM_FALLBACK` to wrap a commercial primary with a self-hosted fallback: a provider outage / rate-limit / connection error transparently re-routes, so there is no single cloud dependency.

```bash
ARDEA_LLM=deepseek ARDEA_LLM_FALLBACK=ollama python run.py --country SG --pillar 6
```

---

## How it works

Hexagonal **ports & adapters** — the LLM, OCR, search, crawler, store, and verifier are all swappable via config (`ARDEA_LLM`, `ARDEA_OCR`, …). The composition root in [`src/ardea/container.py`](src/ardea/container.py) is the only place that picks implementations.

```
country ─▶ L1 Discover ─▶ L2 Extract ─▶ L3 Store ─▶ L4 Map+Verify ─▶ L5 Export ─▶ L6 Audit UI
          SearXNG +        HTML/PDF/OCR   in-memory   semantic filter   CSV/JSON     FastAPI+React
          authority gate   article chunk  (per run)   → LLM (schema)    +logs        PDF.js side-by-side
          + ref-chaser                                → verbatim verify
```

- **Anti-hallucination** ([`domain/verification.py`](src/ardea/domain/verification.py)): the model may only quote; a deterministic check relocates every excerpt in the source and **rejects** paraphrases. Catches the classic OCR distortion (`"shall not transfer"` → `"shall transfer"`).
- **Discovery** is autonomous: an authority gate ([`adapters/authority.py`](src/ardea/adapters/authority.py)) whitelists government domains; a reference-chaser follows citations to amending acts/subsidiary regs to surface **NEW** evidence beyond the sample kit.
- **Taxonomy** is config-driven ([`configs/indicators.yaml`](configs/indicators.yaml)) with two switchable profiles (`guide` default = official RDTII 2.1; `template` = the submission template's reference).

See [`docs/architecture.md`](docs/architecture.md) and the ADRs in [`docs/adr/`](docs/adr/).

## Developer workflow

```bash
make ci        # ruff + format-check + mypy + pytest (the full gate)
make test      # offline tests with coverage
make eval      # score output vs the Round 1 DB (needs the organiser workbook locally; see docs/eval-results.md)
make up        # docker compose: searxng + api + ui (--profile store/graph/oss adds postgres/neo4j/ollama)
make api       # FastAPI audit backend
make ui        # React audit UI (dev server)
```

## Project layout

```
src/ardea/{domain,ports,adapters,pipeline,config,api}   # hexagonal core
configs/         indicators.yaml · authorities.yaml · models.yaml
ui/              React + Vite audit UI
infra/           docker-compose + Dockerfiles + searxng
eval/            accuracy harness vs the Round 1 Database
data/fixtures/   offline stand-ins so the pipeline runs with no network
```

## Responsible AI

ARDEA is built so a legal reviewer can trust — and audit — every output:

- **Anti-hallucination is architectural, not a prompt.** The model may only *quote*; a deterministic verbatim string-match relocates every excerpt in the source and rejects anything unverifiable before export ([`domain/verification.py`](src/ardea/domain/verification.py)). No citation ships that a human can't confirm against the source text.
- **Human-in-the-loop scoring.** Zone-3 scores are advisory; rows route through AUTO_ACCEPT / REVIEW / CONFLICT queues and carry a `needs_verification` flag, so a person confirms before a score is treated as final. The tool produces **AI-assisted research aids, not official legal determinations.**
- **Offline and private by default.** The default run uses no network and no keys — **no legal text leaves the machine** unless a commercial LLM is explicitly configured, and even then a self-hosted open-weight fallback (Ollama/vLLM) can keep processing fully local.
- **Good-citizen crawling.** The live crawler honours `robots.txt`, identifies itself (`ARDEABot` User-Agent), and rate-limits per host.

## Data & licensing

Code is Apache-2.0. The bundled statute texts in [`data/fixtures/`](data/fixtures/) are **condensed research mirrors** of public legislation, provided solely for offline demonstration — they are **not** the official versions. Provenance for each is recorded in [`data/fixtures/manifest.json`](data/fixtures/manifest.json); authoritative texts remain with the respective governments (e.g. Singapore Statutes Online requires attribution and non-representation as official; Australian legislation is CC-BY). See [`NOTICE`](NOTICE).

## License

Apache-2.0 (see [`LICENSE`](LICENSE)). Components are OSI open-source / open-weight; preference for permissive (Apache-2.0) licensing — see [`docs/adr/0005-llm-strategy.md`](docs/adr/0005-llm-strategy.md).
