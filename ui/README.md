# ARDEA Audit UI

A web front-end for the ARDEA engine. Enter an economy, watch the pipeline run in
real time (**Discover → Extract → Map → Verify → Export**), inspect every
authority decision and verbatim citation, and download the official RDTII
submission. Runs **fully offline** — no API keys, no internet, $0.00.

![stack: React + Vite · FastAPI](https://img.shields.io/badge/stack-React%20%2B%20Vite%20%C2%B7%20FastAPI-5b8cff)

---

## Run it (two terminals, from the repo root)

### 1 · Backend — FastAPI on port 8000

```bash
source .venv/bin/activate                 # create it first with `make setup` if needed
pip install -e ".[api]"                    # one-time: installs fastapi + uvicorn
uvicorn ardea.api.app:app --port 8000
```

Check it: `curl localhost:8000/api/health` → `{"status":"ok", ...}`

### 2 · Frontend — Vite dev server on port 5173

```bash
cd ui
npm install                                # one-time
npm run dev
```

Then open **http://localhost:5173** and click **▶ Run engine**.

> **Shortcut:** with the `api` extra installed you can use the Makefile —
> `make api` (terminal 1) and `make ui` (terminal 2).

---

## Using it

- **Economy** — click a chip (**SG · AU · MY**) or type any name; inputs are
  forgiving (`Singapore`, `sg`, even a typo resolve correctly).
- **RDTII pillar** — Pillar 6 (cross-border data) or Pillar 7 (domestic data
  protection & privacy).
- **▶ Run engine** — animates the five pipeline stages with the real run data:
  discovered sources (with authority verdict + provenance), each provision mapped
  and **verbatim-verified**, then the final submission rows.
- **↓ CSV / ↓ JSON** — download the official export.
- **verify ↗** on any row — opens the source document with the cited snippet
  highlighted (PDF.js).

Offline data ships for **SG, AU and MY**; other economies return no rows offline
(they need live mode — see below).

---

## How it works without API keys

ARDEA is hexagonal: every external dependency is a swappable *adapter* selected by
an environment variable, and the defaults are offline-safe:

| Port | Offline default | Live |
|---|---|---|
| LLM | `stub` (deterministic, no call) | `deepseek` / `anthropic` / `ollama` |
| crawler | `fixture` (bundled gov HTML in `data/fixtures/`) | `playwright` |
| search | `seed` | `searxng` |
| embeddings | `hash` | `sentencetransformers` |
| store | in-memory | `postgres` |

The anti-hallucination check (verbatim string-match against the source) is **pure
Python — no LLM**, so citation verification is identical offline and live. A live
run just flips the env vars; the pipeline is the same.

---

## Production build

```bash
npm run build        # → ui/dist (static; served by nginx in infra/)
```
