# 0004 — Dual indicator taxonomy, default to the RDTII Guide

**Status:** Accepted · 2026-06-13

## Context
The provided materials **conflict** on what Pillar 6/7 indicators mean:

- **RDTII 2.1 Guide + the ground-truth Round 1 Database** number them 6.1–6.5 /
  7.1–7.5 (Ban&local-processing / Local-storage / Infrastructure /
  Conditional-flow / Binding-commitments; and Data-protection-framework /
  Cybersecurity / Data-retention / DPIA-DPO / Gov-access).
- **`OUTPUT_TEMPLATE_31MAY.xlsx` "Indicator Reference"** uses a GDPR-style
  decomposition (Prohibition / Adequacy / Contractual / Consent / Other; and
  Legal-basis / Purpose / Subject-rights / Breach-notification / Enforcement).

The output **codes** (`P6-I1`…) are identical in both; only the meanings differ.
This drives 40% of the score (framework alignment).

## Decision
Encode **both** as switchable profiles in
[`configs/indicators.yaml`](../../configs/indicators.yaml); **default to
`guide`** because judges score framework alignment against the Round 1 Database,
which uses the Guide numbering. Select with `ARDEA_TAXONOMY=guide|template`.

## Consequences
- A taxonomy change is a config edit, not code.
- **Open item:** confirm the intended taxonomy with the organizers' Q&A portal
  (`escap-digitaltrade-hackathon@un.org`); update the default if they clarify.
- Indicator `P6-I5` is sourced from the TAPED dataset (not statutes), so it is
  marked `source: third_party` and excluded from regulatory extraction.
