"""Third-party (non-regulatory) indicators — binding cross-border data-flow
commitments for RDTII indicator 6.5 (P6-I5).

RDTII sources 6.5 from the TAPED dataset (treaty status), *not* from statutes,
so the extraction pipeline never mines it — which historically left Pillar 6
structurally incomplete (the indicator was never scored or cited). This module
records 6.5 from a curated, citation-bearing reference set: each commitment
carries a verbatim treaty excerpt that is a substring of its surrounding
context, so a third-party row keeps the same checkable-quote invariant as a
mined statute.

Polarity (RDTII 6.5): party to >=1 BINDING agreement -> score 0 (open); only
mixed / non-binding arrangements, or none on record -> score 1 (restrictive).
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from ardea.domain.absence import ABSENCE_SERVED_BY
from ardea.domain.indicators import IndicatorSpec
from ardea.domain.models import Coverage, DiscoveryTag, IndicatorScore, OutputRow

# Curated reference data, not a model self-report — high but not a flat 1.0.
_COMMITMENT_CONFIDENCE = 0.9


def _short_name(agreement: str) -> str:
    """Prefer the parenthesised short form ("... Agreement (DEPA)" -> "DEPA") so a
    composed rationale stays inside the template's 300-char guidance for the cell."""
    match = re.search(r"\(([^()]+)\)\s*$", agreement)
    return match.group(1) if match else agreement


class Commitment(BaseModel):
    """One trade-agreement data-flow commitment ARDEA can cite for indicator 6.5."""

    agreement: str
    short_name: str = ""
    provision_ref: str = ""
    binding: str = "binding"  # binding | mixed | non_binding
    in_force: str = ""
    source_url: str = ""
    verbatim_excerpt: str
    context: str = ""


class CommitmentSet(BaseModel):
    """An economy's binding-commitment record for a single third-party indicator."""

    country: str
    indicator: str = "P6-I5"
    commitments: list[Commitment] = Field(default_factory=list)
    also_party_to: list[str] = Field(default_factory=list)

    def binding(self) -> list[Commitment]:
        return [c for c in self.commitments if c.binding == "binding"]


def score_commitments(spec: IndicatorSpec, cset: CommitmentSet | None) -> IndicatorScore:
    """Score a 'not in an agreement with binding commitments' indicator (6.5).

    The economy is OPEN (score 0) when it is party to at least one binding
    data-flow agreement; RESTRICTIVE (score 1) when only mixed/non-binding
    arrangements — or none — are on record.
    """
    binding = cset.binding() if cset else []
    extras = cset.also_party_to if cset else []
    if binding:
        score = 0.0
        names = ", ".join(dict.fromkeys(c.short_name or c.agreement for c in binding))
        rationale = f"Party to a binding cross-border data-flow agreement ({names})."
    elif cset and cset.commitments:
        score = 1.0
        rationale = "Only mixed / non-binding cross-border data-flow arrangements on record."
    else:
        score = 1.0
        rationale = "No binding cross-border data-flow agreement on record."
    if extras:
        rationale += " Also party to: " + ", ".join(_short_name(x) for x in extras) + "."
    return IndicatorScore(
        code=spec.code,
        rdtii_number=spec.rdtii_number or "",
        score=score,
        weight=spec.weight,
        coverage=Coverage.UNKNOWN,
        rationale=rationale,
        evidence_count=len(cset.commitments) if cset else 0,
    )


def commitment_rows(country: str, spec: IndicatorSpec, cset: CommitmentSet) -> list[OutputRow]:
    """One cited OutputRow per recorded agreement, so 6.5 is auditable like any
    other provision (the row's ``rdtii_score`` is stamped by the pillar scorer)."""
    extras = ", ".join(_short_name(x) for x in cset.also_party_to)
    rows: list[OutputRow] = []
    for c in cset.commitments:
        rationale = (
            f"{country.upper()} is party to {c.agreement}"
            + (f" ({c.short_name})" if c.short_name else "")
            + f", whose {c.provision_ref} is a {c.binding} commitment on cross-border data flows"
            + (f"; also party to {extras}" if extras else "")
            + "."
        )
        rows.append(
            OutputRow(
                economy=country.upper(),
                law_name=c.agreement,
                law_number=c.short_name,
                last_amended=c.in_force,
                pillar=int(spec.pillar),
                indicator_id=spec.code,
                coverage=Coverage.UNKNOWN,
                sector="",
                article_section=c.provision_ref,
                # RDTII already sources 6.5 from TAPED, so a recorded commitment is
                # KNOWN reference data — never a NEW discovery (no over-claiming).
                discovery_tag=DiscoveryTag.KNOWN,
                location_reference=c.provision_ref,
                verbatim_snippet=c.verbatim_excerpt,
                mapping_rationale=rationale,
                source_url=c.source_url,
                confidence=_COMMITMENT_CONFIDENCE,
                relevance=1.0,
                flag_for_review=False,
                source_urls=[c.source_url] if c.source_url else [],
                law_names=[c.agreement],
                # Notes carries the FULL treaty names (the rationale uses short
                # forms to stay inside the 300-char template guidance).
                notes=f"source=taped; binding={c.binding}"
                + (
                    f"; also_party_to: {', '.join(cset.also_party_to)}"
                    if cset.also_party_to
                    else ""
                ),
                ocr_quality_cer=None,
                source_pdf_path=None,
                raw_context=c.context or c.verbatim_excerpt,
                reasoning_trace=(
                    "Recorded from the TAPED reference dataset (non-regulatory indicator 6.5)."
                ),
                semantic_score=None,
                keyword_score=None,
                served_by="taped-reference",
            )
        )
    return rows


def no_commitment_row(country: str, spec: IndicatorSpec, score: IndicatorScore) -> OutputRow:
    """A cited score-carrying row for 6.5 when the economy has NO recorded binding
    agreement (e.g. India / Mongolia / Russia — not RCEP/CPTPP parties).

    Without this, 6.5 was scored in the pillar aggregate but never appeared as a
    row, so the Provisions table and CSV silently dropped an indicator the Score
    tab showed (#UI-p6i5). It mirrors an absence row's honesty rules: nothing to
    quote (empty snippet), KNOWN tag, recall-bounded (``needs_verification``), and
    the ``absence-synthesis`` marker so it never counts as discovered evidence."""
    return OutputRow(
        economy=country.upper(),
        law_name="",  # no agreement to name — never fabricated
        law_number="",
        last_amended="",
        pillar=int(spec.pillar),
        indicator_id=spec.code,
        coverage=Coverage.UNKNOWN,
        sector="",
        article_section="",
        discovery_tag=DiscoveryTag.KNOWN,
        location_reference="",
        verbatim_snippet="",  # no treaty provision exists to quote
        mapping_rationale=(
            f"{score.rationale} Scored from the TAPED reference dataset (indicator "
            f"6.5 is not mined from statutes)."
        )[:300],
        source_url="",
        confidence=None,
        relevance=None,
        flag_for_review=False,
        needs_verification=True,  # a treaty-status gap should be human-confirmed
        source_urls=[],
        law_names=[],
        notes=f"absence_row: no binding cross-border data-flow agreement on record; {score.rationale}",
        raw_context="",
        reasoning_trace=(
            "No binding data-flow commitment recorded for this economy, so 6.5 is "
            "scored restrictive (1.0) and cited as an absence, not as evidence."
        ),
        served_by=ABSENCE_SERVED_BY,
    )
