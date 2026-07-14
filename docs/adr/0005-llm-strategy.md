# 0005 — Anthropic-SDK adapter (Claude/DeepSeek) + open-weight fallback

**Status:** Accepted · 2026-06-13 · **Amended 2026-07-14 — Gemini live default; OSS via OpenAI-compatible JSON mode**

## Context
The rubric allows a commercial API **if** there is a switchable open-source
fallback, and rewards cost-efficiency. We want top accuracy for the real runs,
cheap iteration during development, and a self-hosted option for judges.

## Decision
The LLM layer is **one adapter built on the Anthropic Python SDK**, parameterised
by `base_url` + `model` ([`adapters/llm/anthropic_sdk.py`](../../src/ardea/adapters/llm/anthropic_sdk.py)).
Because DeepSeek exposes an Anthropic-compatible endpoint, the same code path
drives:

- **DeepSeek** (`deepseek-chat`) — cheap **dev/test** default, via
  `base_url=https://api.deepseek.com/anthropic`.
- **Claude** (`claude-haiku-4-5-20251001` bulk, `claude-sonnet-4-6` /
  `claude-opus-4-8` for conflict adjudication) — **accuracy** runs.
- **Qwen2.5** via Ollama/vLLM — **open-weight fallback** (`ARDEA_LLM=ollama`).

Structured output is enforced via Messages **tool-use** (Anthropic/DeepSeek) or
Outlines (OSS). A deterministic `stub` adapter backs offline tests and the slice.

## Consequences
- Provider swap = env var; satisfies the "switchable open-source fallback" clause.
- Prefer **Qwen2.5 (Apache-2.0)** over Llama-licensed weights for clean licensing.
- Per-token pricing for `cost_estimate.json` lives in
  [`configs/models.yaml`](../../configs/models.yaml); refresh from provider docs.

## Amendment (2026-07-14)
What shipped diverges in two details. The **live** engine at HEAD is **Gemini**
(`ARDEA_LLM=gemini`, `gemini-2.5-flash`) via a dedicated `google-genai` adapter
added after this ADR — it is the only provider with a working key and the OCI
deployment default (`infra/oci/docker-compose.override.yml`). And the
open-weight fallback (`ARDEA_LLM=ollama`, also vLLM) ships as an
**OpenAI-compatible adapter** (`adapters/llm/openai_compatible.py`) that
enforces structured output with JSON mode + schema-in-prompt — not Outlines as
written above (the `oss` extra still carries Outlines for a future constrained
decoder, but no shipped path uses it).
