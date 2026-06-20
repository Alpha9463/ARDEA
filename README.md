# ARDEA — Autonomous Regulatory Discovery & Evidence Analyser

> Give it a country, get back **article-level, citation-verified RDTII Pillar 6 & 7 mappings** — discovered autonomously, every claim traceable to verbatim source text.

ARDEA is a self-hostable AI pipeline for the UN/ESCAP × KMITL **Global Hackathon on Using AI for Digital Trade Regulatory Analysis**. It automates **Zone 1 (discover → retrieve)** and **Zone 2 (extract → map → cite)** of the RDTII data-collection workflow, with anti-hallucination enforced **architecturally** (schema-constrained generation + a deterministic verbatim string-match that rejects any unverifiable citation before export).

[![CI](https://github.com/OWNER/ardea/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)

---

## Setup

```bash
git clone <repo> && cd ardea
make setup            # creates .venv and installs dev + light runtime deps (uv)
cp .env.example .env  # optional: only needed for live LLM/crawl; defaults run offline
```

> No `uv`? `python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev,extract,eval,llm]"`.

## Run (one command)

```bash
python run.py --country SG --pillar 6
```

Works **offline out of the box** (deterministic stub LLM + bundled fixture), so a reviewer can run it with zero API keys. Inputs are forgiving — `--country Singapore`, `sg`, or even a typo all resolve.

For a **live** run, set the profiles in `.env` (DeepSeek is the cheap default; Claude for accuracy; Qwen2.5 via Ollama as the open-weight fallback) and:

```bash
ARDEA_LLM=deepseek ARDEA_SEARCH=searxng ARDEA_CRAWLER=playwright python run.py --country SG --pillar 6
```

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
| `SG_P6.csv` | Policy judge — exact official template columns, reviewable row-by-row in Excel |
| `SG_P6.json` | Technical judge — provisions + run metadata |
| `discovery_log.json` | Every source seen and how the authority gate judged it |
| `cost_estimate.json` | Token + USD accounting for the run |

Every row carries a **verbatim snippet** that is guaranteed to string-match its source document (or it is not exported).

## Pinned versions

All dependencies are pinned in [`pyproject.toml`](pyproject.toml) (no `latest`). Default models: dev/test → DeepSeek `deepseek-chat`; accuracy → Claude `claude-haiku-4-5-20251001` / `claude-sonnet-4-6`; open-weight fallback → `qwen2.5:7b-instruct`. OCR → Tesseract 5 (PaddleOCR optional). See [`configs/models.yaml`](configs/models.yaml).

## Open-source fallback (commercial API used)

The LLM layer is **one Anthropic-SDK adapter** parameterised by `base_url` + `model`. Switch from a commercial API to self-hosted open weights with a single env var — no code change:

```bash
ARDEA_LLM=ollama python run.py --country SG --pillar 6   # Qwen2.5-7B, fully self-hosted
```

---

## How it works

Hexagonal **ports & adapters** — the LLM, OCR, search, crawler, store, and verifier are all swappable via config (`ARDEA_LLM`, `ARDEA_OCR`, …). The composition root in [`src/ardea/container.py`](src/ardea/container.py) is the only place that picks implementations.

```
country ─▶ L1 Discover ─▶ L2 Extract ─▶ L3 Store ─▶ L4 Map+Verify ─▶ L5 Export ─▶ L6 Audit UI
          SearXNG +        HTML/PDF/OCR   Postgres    semantic filter   CSV/JSON     FastAPI+React
          authority gate   article chunk  (+Neo4j)    → LLM (schema)    +logs        PDF.js side-by-side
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
make eval      # score output against the Round 1 ground-truth DB
make up        # docker compose: postgres + neo4j + searxng + api + ui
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

## License

Apache-2.0 (see [`LICENSE`](LICENSE)). Components are OSI open-source / open-weight; preference for permissive (Apache-2.0) licensing — see [`docs/adr/0005-llm-strategy.md`](docs/adr/0005-llm-strategy.md).
