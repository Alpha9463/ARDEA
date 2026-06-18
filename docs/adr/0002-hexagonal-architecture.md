# 0002 — Hexagonal (ports & adapters)

**Status:** Accepted · 2026-06-13

## Context
The rubric awards 15 points for a *modular backend* — "swap the LLM or OCR engine
without rewriting the core pipeline" — and judges actively test it. Accuracy work
also benefits from being able to A/B adapters (e.g. hash vs BGE-M3 embeddings).

## Decision
Adopt **hexagonal / ports-&-adapters**. A pure domain core (models, indicator
registry, citation verifier, scoring) depends on nothing. Every external concern
is a `typing.Protocol` port in [`src/ardea/ports`](../../src/ardea/ports/__init__.py)
with one or more adapters. The composition root
([`container.py`](../../src/ardea/container.py)) is the only module that selects
implementations, driven by env vars.

## Consequences
- Swapping LLM/OCR/store/search is a config change, demonstrable live.
- The domain core is trivially unit-testable with no mocks.
- Offline-safe defaults (stub LLM, hash embed, fixture crawler) make the whole
  pipeline runnable with zero services — important for CI and for a reviewer.
- Slight indirection cost; mitigated by keeping ports small and explicit.
