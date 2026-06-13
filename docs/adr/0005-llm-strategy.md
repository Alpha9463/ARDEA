# 0005 — Anthropic-SDK adapter (Claude/DeepSeek) + open-weight fallback

**Status:** Accepted · 2026-06-13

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
