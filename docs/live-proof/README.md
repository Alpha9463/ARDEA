# Live proof — real Gemini + self-hosted Qwen runs, committed verbatim

These are **unedited artifacts of real live-LLM runs** (Google `gemini-2.5-flash`),
committed so a judge can audit the multilingual path without a key. They prove the
one thing the offline demo cannot: that the pipeline **maps original-language
statutes** — quoting them verbatim in their own script — and that the deterministic
anti-hallucination gate holds for non-Latin text.

| Slice | Original-language rows (verbatim, gate-verified) | Cost |
|---|---|---|
| `CN_P6/` | PIPL **第三十八条 / 第四十条** — Chinese, quoted in hanzi | $0.0015 |
| `RU_P6/` | 152-FZ **Статья 18 / Статья 12** — Russian, quoted in Cyrillic | ~$0.001 |
| `TH_P7/` | PDPA **มาตรา ๑๙ / มาตรา ๔๑** — Thai, incl. Thai numerals | ~$0.001 |

Every foreign-script row also carries an **`EN gloss:` note** — a one-line English
rendering for reviewers who cannot read the source script — while the
`Verbatim Snippet` cell stays in the **original language** (the string-match gate
rejects any translation there, so a hallucinated or paraphrased citation cannot
ship). `served_by` on each row records the model that actually produced it.

## The open-weights swap proof (`SG_P6/`)

The rubric's "no vendor lock-in" clause demands a **switchable open-source
fallback**. `SG_P6/` is that proof: the identical pipeline, swapped to fully
self-hosted open weights by **one environment variable** — no code change:

```bash
ollama serve && ollama pull qwen2.5:7b-instruct
ARDEA_LLM=ollama python run.py --country SG --pillar 6 --out docs/live-proof
```

Result: `model_version=qwen2.5:7b-instruct…`, **10 rows (9 mined)** including the
PDPA s26 transfer restriction, the **OCR'd scanned Transfer Regulations**, and the
Companies Act s199 — every snippet verbatim-verified, calibrated confidences
0.80–0.90, **cost $0.0000**, ~100 s wall-clock on an Apple M4 Pro, no cloud, no
key, no data leaving the machine.

## Live dress rehearsal (full live stack, 3 Jul 2026)

The complete live path — **Playwright crawl of the real government portals**
(robots-aware, per-host politeness) + **SearXNG discovery** + **live Gemini
mapping** — rehearsed end-to-end via `scripts/live_smoke.py`:

| Economy | Live result |
|---|---|
| SG | **PASS** — 22 rows · 20 NEW · 40 sources · fidelity 100% |
| AU | **PASS** — 5 rows · 40 sources · fidelity 100% |
| MY | **PASS** — 8 rows · 3 NEW · 45 sources · fidelity 100% |
| **TL (hold-out)** | **PASS** — 5 rows · 1 NEW · **66 live sources** · fidelity 100% |

The rehearsal also *earned its keep*: Australia's first run exposed a real live
bug (a verbose page drove Gemini past `max_output_tokens`, and the truncated
JSON killed the run). Fixed the same day — the adapter now retries once with a
doubled output ceiling, and one chunk's provider failure degrades to "that chunk
yields nothing" instead of failing the economy. Known WAF/JS-gated portals
(`force_render_hosts:` in `authorities.yaml`) go straight to the real browser.

## How these were produced

```bash
ARDEA_LLM=gemini ARDEA_LLM_MODEL=gemini-2.5-flash \
  python run.py --country CN --pillar 6 --out docs/live-proof
# likewise: --country RU --pillar 6 · --country TH --pillar 7
```

Discovery uses the bundled corpus (which includes the ORIGINAL Chinese / Russian /
Thai texts alongside the English mirrors); the **mapping is fully live** — every
provision here was read, mapped, and quoted by Gemini, then verbatim-verified
against the source. Re-running with a `GEMINI_API_KEY` reproduces the shape (LLM
output varies run to run; the gate guarantees every exported quote is real).

`cost_estimate.json` in each folder carries the measured token counts and USD for
that run. Only rows that **passed** verification are exported — citation fidelity
in these files is 100% by construction, not by sampling.

> **Format note:** these artifacts predate the #121 official-cell fidelity pass
> (year-only `Last Amended`, ≤300-char rationales, enforced on
> `submission/outputs/`). They are raw, unedited outputs of the recorded live
> runs and are deliberately left untouched.
