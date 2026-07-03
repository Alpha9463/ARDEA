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
from ardea.domain.models import Coverage, DataType, EconomyScope, IndicatorScore, PillarScore

_PERSONAL = re.compile(r"\bpersonal data\b|\bdata subject\b|\bpersonal information\b", re.I)
_HORIZONTAL = re.compile(
    r"\bany organisation\b|\bany organization\b|\bany person\b|\bacross sectors\b|\bhorizontal\b",
    re.I,
)
# 7.4 four-level scale needs to tell a Data Protection OFFICER requirement (the
# strongly-weighted level) from a Data Protection Impact ASSESSMENT one (the
# 0.25 level), so the scorer inspects the evidence for each.
_DPO = re.compile(
    r"\bdata protection officer\b|\bDPO\b|(?:appoint|designate)\w*\b[^.]{0,40}\bofficer\b",
    re.I,
)
_DPIA = re.compile(
    r"\bdata protection impact assessment\b|\bDPIA\b|\bprivacy impact assessment\b",
    re.I,
)


@dataclass(frozen=True)
class Evidence:
    """One accepted in-scope mapping's signals, as seen by the scorer."""

    text: str
    coverage: Coverage = Coverage.UNKNOWN
    data_type: DataType = DataType.UNKNOWN
    economy_scope: EconomyScope = EconomyScope.UNKNOWN


@dataclass(frozen=True)
class CoverageSignal:
    has_evidence: bool = False
    mentions_personal_data: bool = False
    is_horizontal: bool = False
    is_sectoral: bool = False
    # 6.1 third axis (#Z2-09): True only when EVERY accepted evidence explicitly
    # targets a single named destination economy — conservative, so an unknown
    # scope (the common case, incl. the offline stub) never caps a score.
    single_economy_only: bool = False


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
    single_only = bool(evidence) and all(e.economy_scope is EconomyScope.SINGLE for e in evidence)
    return CoverageSignal(
        has_evidence=bool(evidence),
        mentions_personal_data=mentions_personal,
        is_horizontal=is_horizontal,
        single_economy_only=single_only,
        is_sectoral=is_sectoral,
    )


def _is_binary(spec: IndicatorSpec) -> bool:
    keys = set(spec.scoring)
    return keys == {"1", "0"}


def _is_four_level_dpo(spec: IndicatorSpec) -> bool:
    """7.4 alone uses the DPO/DPIA four-level scale (1 / 0.5 / 0.25 / 0)."""
    return set(spec.scoring) == {"1", "0.5", "0.25", "0"}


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
        # Sector-limited statute OR a partial norm (e.g. a constitutional guarantee
        # with no implementing law, like Timor-Leste s38) — either way not the
        # comprehensive cross-sectoral framework the 0-band requires.
        return out(0.5, "Framework found but not confirmed as comprehensive/cross-sectoral.")

    # 7.4 (DPO/DPIA), four levels: a Data Protection OFFICER requirement is the
    # strongly-weighted level (horizontal 1 / sectoral 0.5); a DPIA-only rule with
    # no DPO is the distinct 0.25 level. The generic graded scale below can only
    # yield 1 / 0.5, so 0.25 would never be produced without this branch.
    if _is_four_level_dpo(spec):
        blob = "\n".join(e.text for e in ev)
        if _DPO.search(blob):
            if sig.is_sectoral and not sig.is_horizontal:
                return out(0.5, "DPO required only for a specific sector.")
            if sig.is_horizontal or sig.mentions_personal_data:
                return out(1.0, "DPO required across all sectors (personal data).")
            return out(0.5, "DPO requirement found; horizontal coverage unconfirmed.")
        if _DPIA.search(blob):
            return out(0.25, "Only a DPIA is required (no DPO).")
        # Mapped to 7.4 but neither an officer nor an assessment phrase surfaced —
        # treat as the weakest positive signal rather than a full DPO requirement.
        return out(0.25, "Impact-assessment signal without an explicit DPO.")

    if _is_binary(spec):
        return out(1.0, "At least one qualifying requirement found.")

    # 6.1's third axis (#Z2-09): the rubric's own 0.5 band includes a measure
    # aimed at "a single economy". Cap only when the rubric says so AND every
    # accepted evidence explicitly targets one named destination economy.
    if sig.single_economy_only and _is_single_economy_capped(spec):
        return out(0.5, "Measure targets a single named economy (rubric caps at 0.5).")

    # Graded presence indicator (1 / 0.5 / 0): personal-data OR horizontal -> 1.
    if sig.mentions_personal_data or sig.is_horizontal:
        return out(1.0, "Requirement covers personal data or applies horizontally.")
    return out(0.5, "Requirement applies to non-personal or sector-specific data.")


def _is_single_economy_capped(spec: IndicatorSpec) -> bool:
    """True when the indicator's own 0.5 rubric band names the single-economy case
    (6.1). Derived from the rubric text so it cannot drift from indicators.yaml."""
    return "single economy" in spec.scoring.get("0.5", "").lower()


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
