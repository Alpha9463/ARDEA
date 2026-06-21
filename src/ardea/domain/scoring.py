"""Zone-3 indicator scoring (optional → extra points).

Aggregates accepted, in-scope provision mappings into the RDTII 0 / 0.5 / 1 score
per indicator, then rolls the indicators up into a weight-aggregated pillar score
(0–1) using the differential weights in ``indicators.yaml``.

Scoring now prefers the mapper's structured signals — ``coverage``
(horizontal/sectoral) and ``data_type`` (personal/non-personal) — and falls back
to lexical signals only when those are unknown. It remains deliberately
conservative and fully explainable; refinement is roadmap step 7. Scores are
advisory and always shown with the evidence that produced them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ardea.domain.indicators import IndicatorSpec
from ardea.domain.models import Coverage, DataType, IndicatorScore, PillarScore

_PERSONAL = re.compile(r"\bpersonal data\b|\bdata subject\b|\bpersonal information\b", re.I)
_HORIZONTAL = re.compile(
    r"\bany organisation\b|\bany organization\b|\bany person\b|\bacross sectors\b|\bhorizontal\b",
    re.I,
)


@dataclass(frozen=True)
class Evidence:
    """One accepted in-scope mapping's signals, as seen by the scorer."""

    text: str
    coverage: Coverage = Coverage.UNKNOWN
    data_type: DataType = DataType.UNKNOWN


@dataclass(frozen=True)
class CoverageSignal:
    has_evidence: bool = False
    mentions_personal_data: bool = False
    is_horizontal: bool = False
    is_sectoral: bool = False


def signal_from_evidence(evidence: list[Evidence]) -> CoverageSignal:
    """Fuse the mapper's structured signals with a lexical fallback.

    The structured ``coverage``/``data_type`` the mapper emits take precedence; the
    lexical regex is consulted ONLY when the structured signal is UNKNOWN, so a
    SECTORAL / NON_PERSONAL classification is never overridden by an incidental
    phrase match (which would wrongly inflate a graded indicator's score)."""
    blob = "\n".join(e.text for e in evidence)
    structured_h = any(e.coverage is Coverage.HORIZONTAL for e in evidence)
    is_sectoral = any(e.coverage is Coverage.SECTORAL for e in evidence)
    coverage_known = structured_h or is_sectoral
    is_horizontal = structured_h or (not coverage_known and bool(_HORIZONTAL.search(blob)))

    personal_known = any(e.data_type is DataType.PERSONAL for e in evidence)
    nonpersonal_known = any(e.data_type is DataType.NON_PERSONAL for e in evidence)
    data_known = personal_known or nonpersonal_known
    mentions_personal = personal_known or (not data_known and bool(_PERSONAL.search(blob)))
    return CoverageSignal(
        has_evidence=bool(evidence),
        mentions_personal_data=mentions_personal,
        is_horizontal=is_horizontal,
        is_sectoral=is_sectoral,
    )


def _is_binary(spec: IndicatorSpec) -> bool:
    keys = set(spec.scoring)
    return keys == {"1", "0"}


def _is_absence_indicator(spec: IndicatorSpec) -> bool:
    """'Lack of ...' indicators invert: finding strong coverage scores LOW."""
    return spec.name.lower().startswith("lack of")


def _coverage_label(sig: CoverageSignal) -> Coverage:
    if sig.is_horizontal:
        return Coverage.HORIZONTAL
    if sig.is_sectoral:
        return Coverage.SECTORAL
    return Coverage.UNKNOWN


def _as_evidence(items: list[Evidence] | list[str]) -> list[Evidence]:
    """Accept either Evidence objects or bare excerpt strings (lexical fallback)."""
    return [it if isinstance(it, Evidence) else Evidence(text=str(it)) for it in items]


def score_indicator(spec: IndicatorSpec, evidence: list[Evidence] | list[str]) -> IndicatorScore:
    """Score one indicator (0 / 0.5 / 1) from its accepted in-scope evidence."""
    ev = _as_evidence(evidence)
    sig = signal_from_evidence(ev)
    n = len(ev)

    def out(score: float, rationale: str) -> IndicatorScore:
        return IndicatorScore(
            code=spec.code,
            rdtii_number=spec.rdtii_number or "",
            score=score,
            weight=spec.weight,
            coverage=_coverage_label(sig),
            rationale=rationale,
            evidence_count=n,
        )

    if not sig.has_evidence:
        # Absence ('lack of ...') indicators score 1 when nothing was found (the
        # 'lack' is real); presence indicators score 0.
        return out(
            1.0 if _is_absence_indicator(spec) else 0.0,
            "No regulatory evidence found for this indicator.",
        )

    if _is_absence_indicator(spec):
        if sig.is_horizontal:
            return out(0.0, "Comprehensive, cross-sectoral framework found.")
        return out(0.5, "Framework found but appears sector-specific.")

    if _is_binary(spec):
        return out(1.0, "At least one qualifying requirement found.")

    # Graded presence indicator (1 / 0.5 / 0): personal-data OR horizontal -> 1.
    if sig.mentions_personal_data or sig.is_horizontal:
        return out(1.0, "Requirement covers personal data or applies horizontally.")
    return out(0.5, "Requirement applies to non-personal or sector-specific data.")


def score_pillar(pillar: int, scores: list[IndicatorScore]) -> PillarScore:
    """Weight-aggregate indicator scores into a pillar score (0–1).

    Uses each indicator's differential weight; indicators without a weight fall
    back to equal weighting so a partial taxonomy still produces a sane number.
    """
    if not scores:
        return PillarScore(pillar=pillar, score=0.0, indicators=[])
    total_w = sum((s.weight or 0.0) for s in scores)
    if total_w > 0:
        agg = sum(s.score * (s.weight or 0.0) for s in scores) / total_w
    else:
        agg = sum(s.score for s in scores) / len(scores)
    return PillarScore(pillar=pillar, score=round(agg, 4), indicators=scores)
