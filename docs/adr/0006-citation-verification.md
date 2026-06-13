# 0006 — Architectural citation verification

**Status:** Accepted · 2026-06-13

## Context
Citation fidelity is scored and is the whole point of a policy-grade instrument:
paraphrased or hallucinated quotations are worthless to a reviewer. Prompt
instructions ("quote exactly") are not a guarantee.

## Decision
Make citation fidelity an **architectural invariant**, not a prompt:

1. **Constrained generation** — the model must return a fixed schema with a
   `verbatim_excerpt` field (tool-use / Outlines).
2. **Deterministic verbatim verification**
   ([`domain/verification.py`](../../src/ardea/domain/verification.py)) — relocates
   the excerpt in the *real* source text (tolerant of whitespace and
   smart-quote/dash variants, never of paraphrase), rewrites the citation to the
   source's own substring + true char offsets, and **rejects** anything it cannot
   find. Rejected mappings never reach the output.
3. **Independent classifier** (`VerifierPort`, DeBERTa NLI) as an uncorrelated
   second opinion → disagreements go to the CONFLICT queue.

## Consequences
- Every exported row is guaranteed verbatim-locatable in its source. The
  end-to-end test asserts this invariant.
- Catches the canonical OCR-distortion failure (`"shall not transfer"` read as
  `"shall transfer"`): the model's quote no longer matches the source → rejected.
- A correct mapping can be dropped if the model quotes loosely; acceptable —
  precision over recall for a legal instrument, with REVIEW/CONFLICT queues to
  recover borderline cases.
