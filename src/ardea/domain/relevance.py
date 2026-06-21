"""Relevance gate — is a mapping IN RDTII SCOPE?

The methodology separates two signals the engine used to conflate into one float:

* **Confidence** — how sure the extractor is that the quote/match is correct.
* **Relevance** — how squarely the clause falls within the indicator's RDTII
  scope (its ``scope_notes``).

This module computes the relevance signal and enforces the explicit scope
carve-outs as a deterministic backstop to the model's own judgement — chiefly the
**government-data carve-out**: measures applied to government data are NOT scored
for the cross-border indicators (6.1–6.4) or retention (7.3), because RDTII
targets commercial transactions. An out-of-scope mapping is kept for transparency
but flagged for review and excluded from Zone-3 scoring. Pure / no I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ardea.domain.indicators import IndicatorSpec

# Government / public-sector data scope language (the carve-out trigger).
_GOV_DATA_RE = re.compile(
    r"\bgovernment data\b|\bpublic[- ]sector data\b|\bpublic authority data\b|"
    r"\bdata held by (?:a |the )?(?:public|government)\b|\bpublic agency data\b",
    re.I,
)

DEFAULT_RELEVANCE = 0.6  # when the model is silent, assume in-scope but uncertain
IN_SCOPE_THRESHOLD = 0.5


@dataclass(frozen=True)
class ScopeVerdict:
    relevance: float  # 0..1 in-scope relevance
    in_scope: bool
    reason: str


def has_government_carveout(spec: IndicatorSpec) -> bool:
    """True if the indicator's scope_notes exclude government data from scoring."""
    notes = spec.scope_notes.lower()
    return "government data" in notes and ("not scored" in notes or "not listed" in notes)


def assess_relevance(
    spec: IndicatorSpec, excerpt: str, model_relevance: float = 0.0
) -> ScopeVerdict:
    """Combine the model's relevance with the indicator's deterministic scope rules."""
    if has_government_carveout(spec) and _GOV_DATA_RE.search(excerpt or ""):
        rel = min(model_relevance, 0.2) if model_relevance else 0.2
        return ScopeVerdict(
            relevance=round(rel, 2), in_scope=False, reason="out_of_scope:government_data"
        )
    rel = model_relevance if model_relevance > 0 else DEFAULT_RELEVANCE
    return ScopeVerdict(
        relevance=round(rel, 2), in_scope=rel >= IN_SCOPE_THRESHOLD, reason="in_scope"
    )
