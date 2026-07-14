# ARDEA runbook

Operational notes for development and the **live demo** (the engine must produce
output in real time in front of the panel).

## Profiles

ARDEA selects adapters from env vars. Two canonical profiles:

| | Offline (default) | Live |
|---|---|---|
| `ARDEA_LLM` | `stub` | `deepseek` (cheap) / `anthropic` (accuracy) / `ollama` (self-hosted) |
| `ARDEA_SEARCH` | `seed` | `searxng` |
| `ARDEA_CRAWLER` | `fixture` | `playwright` |
| `ARDEA_EMBED` | `hash` | `sentencetransformers` |
| `ARDEA_VERIFIER` | `noop` | `deberta` |

(The store is in-memory in every profile and the Neo4j graph adapter is not
wired into the runner — see the ADR-0003 amendment; `ARDEA_STORE`/`ARDEA_GRAPH`
are reserved, not live switches.)

The offline profile needs **no services and no keys** — use it for CI, tests, and
a safe fallback if the network is flaky during the demo.

## Live demo checklist

```bash
bash scripts/demo_setup.sh     # 13 idempotent pre-flight checks (venv, services, keys)
                               # (make setup-all is a known landmine — the deferred
                               #  pydantic/google-genai pin; use the pre-built venv)
make up                        # searxng + api + ui (--profile oss adds local ollama)
cp .env.example .env           # set GEMINI_API_KEY — the working live engine (see state-of-play)
python run.py --country SG --pillar 6        # primary path
python run.py --country MY --pillar 7        # the hard 20-pt economy
make api & make ui             # audit UI at http://localhost:5173
```

- **OCR walkthrough (required video):** run the pipeline against a scanned
  fixture (the tracked `data/fixtures/my_pdpa_transfer_scanned.pdf`, or the
  organiser originals under `Database/Sample legislations/PDF of scanned
  documents/` — untracked, local only) with `ARDEA_OCR=tesseract` to show
  OCR → correct citation, and demonstrate the string-match gate catching an
  OCR-distorted clause.
- **Modularity proof (15 pts):** `ARDEA_LLM=ollama python run.py ...` — swap the
  commercial LLM for self-hosted Qwen2.5 with one env var, no code change.
- **Fallback:** if a live service misbehaves on stage, drop the relevant var back
  to its offline value; the run still completes and exports.

## Evaluating accuracy

```bash
make eval                                  # SG, Pillars 6 & 7 vs the Round 1 DB
python -m eval.run --countries SG,AU,MY    # full Round 1 (needs live fixtures/adapters)
```

Outputs `eval/report.md` + `eval/report.json` (indicator recall, NEW-evidence
count, citation-fidelity rate).

## Troubleshooting

- **`No fixture registered for URL`** — you're on the offline crawler but asked
  for a country/URL without a fixture. Switch to `ARDEA_CRAWLER=playwright` or add
  a fixture to `data/fixtures/manifest.json`.
- **`LLM adapter ... is not wired yet`** — `ARDEA_LLM` points at a profile whose
  adapter isn't implemented (e.g. `vllm`); use `stub`, `deepseek`, `anthropic`, or
  `ollama`.
- **Typer parses options as positionals** — ensure `click==8.1.7` (pinned);
  Click ≥ 8.2 breaks Typer 0.12.5.
