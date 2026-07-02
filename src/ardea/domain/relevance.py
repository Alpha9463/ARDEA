"""Relevance gate — is a mapping IN RDTII SCOPE?

The methodology separates two signals the engine used to conflate into one float:

* **Confidence** — how sure the extractor is that the quote/match is correct.
* **Relevance** — how squarely the clause falls within the indicator's RDTII
  scope (its ``scope_notes``).

This module computes the relevance signal and enforces the explicit scope
carve-outs as a deterministic backstop to the model's own judgement — chiefly the
**government-data carve-out**: measures applied to government data are NOT scored
for the cross-border indicators (6.1–6.4) or retention (7.3), because RDTII
targets commercial transactions; and the **enabling-power carve-out** (#49): a
clause that merely grants a power to make subsidiary rules is not itself a
measure and must not score as an active restriction. An out-of-scope mapping is
kept for transparency but flagged for review and excluded from Zone-3 scoring.
Pure / no I/O.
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

# Bare ENABLING POWER language (#49): "The Minister may make regulations…" grants
# a power to regulate — it is NOT itself a measure and must not score as an active
# restriction. Match is bounded within one sentence (no '.' crossing) so a power
# clause in a long excerpt cannot shadow a separate substantive obligation.
_ENABLING_POWER_RE = re.compile(
    r"\b(?:minister|authority|commission(?:er)?|agency|governor|secretary|council)\b"
    r"[^.]{0,80}?\bmay\b[^.]{0,60}?\b(?:make|prescribe|issue|adopt)\b"
    r"[^.]{0,60}?\b(?:regulations?|rules|orders?|notifications?|codes? of practice|"
    r"guidelines|subsidiary legislation)\b",
    re.I,
)
# Obligation language marking the excerpt as SUBSTANTIVE — if ANY is present the
# clause imposes duties itself, so the enabling-power carve-out must not fire. Covers
# standard statutory prohibition/condition drafting beyond shall/must, so a genuine
# restriction phrased "may not …", "no person may …", "permitted only …", "it is
# unlawful …", "an offence" is NOT mistaken for a bare power to regulate.
_OBLIGATION_RE = re.compile(
    r"\b(?:shall|must|is required to|are required to|shall not|must not|may not|"
    r"is prohibited|are prohibited|prohibits|commits an offence|an offence|"
    r"is an offence|is liable|are liable|penalt(?:y|ies)|unlawful|"
    r"(?:is|are) permitted only|permitted only|"
    r"no (?:person|organisation|organization|entity) (?:may|shall|is))\b",
    re.I,
)

DEFAULT_RELEVANCE = 0.6  # when the model is silent, assume in-scope but uncertain
IN_SCOPE_THRESHOLD = 0.5


def is_bare_enabling_power(excerpt: str) -> bool:
    """True when the excerpt ONLY grants a power to make subsidiary rules (#49).

    An enabling power is not a measure: "the Minister may make regulations on data
    transfers" scores nothing until regulations exist. Any obligation language in
    the excerpt defeats the carve-out — a clause that both empowers AND imposes
    duties is substantive and scores normally."""
    text = excerpt or ""
    return bool(_ENABLING_POWER_RE.search(text)) and not _OBLIGATION_RE.search(text)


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
    spec: IndicatorSpec, excerpt: str, model_relevance: float | None = None
) -> ScopeVerdict:
    """Combine the model's relevance with the indicator's deterministic scope rules.

    ``model_relevance`` is None when the model emitted no relevance (we then assume
    in-scope-but-uncertain). An explicit value is honoured as-is — crucially an
    explicit 0.0 means "out of scope" and must NOT be rebound to the default."""
    if has_government_carveout(spec) and _GOV_DATA_RE.search(excerpt or ""):
        rel = min(model_relevance, 0.2) if model_relevance else 0.2
        return ScopeVerdict(
            relevance=round(rel, 2), in_scope=False, reason="out_of_scope:government_data"
        )
    # Enabling power != measure (#49): a clause that only grants a power to make
    # subsidiary rules is excluded from scoring for EVERY regulatory indicator
    # (kept + flagged for transparency, like the government-data carve-out).
    if is_bare_enabling_power(excerpt):
        rel = min(model_relevance, 0.2) if model_relevance else 0.2
        return ScopeVerdict(
            relevance=round(rel, 2), in_scope=False, reason="out_of_scope:enabling_power"
        )
    rel = model_relevance if model_relevance is not None else DEFAULT_RELEVANCE
    in_scope = rel >= IN_SCOPE_THRESHOLD
    reason = "in_scope" if in_scope else "out_of_scope:low_relevance"
    return ScopeVerdict(relevance=round(rel, 2), in_scope=in_scope, reason=reason)
