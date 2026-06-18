"""Zone-3 indicator scoring (optional → extra points).

Aggregates accepted provision mappings into the RDTII 0 / 0.5 / 1 score per
indicator per economy, following the rubric encoded in ``indicators.yaml``.

This is a first-pass, signal-based heuristic (the rubric depends on subtle
"personal vs non-personal" and "horizontal vs sectoral" judgements). It is
deliberately conservative and fully explainable; refinement is roadmap step 7.
Scores are advisory and always shown with the evidence that produced them.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from ardea.domain.indicators import IndicatorSpec

_PERSONAL = re.compile(r"\bpersonal data\b|\bdata subject\b|\bpersonal information\b", re.I)
_HORIZONTAL = re.compile(
    r"\bany organisation\b|\bany organization\b|\bany person\b|\bacross sectors\b|\bhorizontal\b",
    re.I,
)


class CoverageSignal(BaseModel):
    """What the accepted evidence tells us about an indicator's coverage."""

    has_evidence: bool = False
    mentions_personal_data: bool = False
    is_horizontal: bool = False


def signal_from_texts(texts: list[str]) -> CoverageSignal:
    blob = "\n".join(texts)
    return CoverageSignal(
        has_evidence=bool(texts),
        mentions_personal_data=bool(_PERSONAL.search(blob)),
        is_horizontal=bool(_HORIZONTAL.search(blob)),
    )


class IndicatorScore(BaseModel):
    code: str
    score: float
    rationale: str
    evidence_count: int


def _is_binary(spec: IndicatorSpec) -> bool:
    keys = set(spec.scoring)
    return keys == {"1", "0"} or keys == {"0", "1"}


def _is_absence_indicator(spec: IndicatorSpec) -> bool:
    """'Lack of ...' indicators invert: finding strong coverage scores LOW."""
    return spec.name.lower().startswith("lack of")


def score_indicator(spec: IndicatorSpec, evidence_texts: list[str]) -> IndicatorScore:
    """Score one indicator from its accepted evidence excerpts."""
    sig = signal_from_texts(evidence_texts)
    n = len(evidence_texts)

    if not sig.has_evidence:
        # Absence indicators score 1 when nothing was found (the "lack" is real);
        # presence indicators score 0.
        score = 1.0 if _is_absence_indicator(spec) else 0.0
        return IndicatorScore(
            code=spec.code,
            score=score,
            rationale="No regulatory evidence found for this indicator.",
            evidence_count=0,
        )

    if _is_absence_indicator(spec):
        # Found a framework: comprehensive/horizontal -> 0, sectoral-only -> 0.5.
        if sig.is_horizontal:
            return IndicatorScore(
                code=spec.code,
                score=0.0,
                rationale="Comprehensive, cross-sectoral framework found.",
                evidence_count=n,
            )
        return IndicatorScore(
            code=spec.code,
            score=0.5,
            rationale="Framework found but appears sector-specific.",
            evidence_count=n,
        )

    if _is_binary(spec):
        return IndicatorScore(
            code=spec.code,
            score=1.0,
            rationale="At least one qualifying requirement found.",
            evidence_count=n,
        )

    # Graded presence indicator (1 / 0.5 / 0).
    if sig.mentions_personal_data or sig.is_horizontal:
        return IndicatorScore(
            code=spec.code,
            score=1.0,
            rationale="Requirement covers personal data or applies horizontally.",
            evidence_count=n,
        )
    return IndicatorScore(
        code=spec.code,
        score=0.5,
        rationale="Requirement applies to non-personal or sector-specific data.",
        evidence_count=n,
    )
