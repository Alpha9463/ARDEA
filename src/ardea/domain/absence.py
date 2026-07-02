"""Absence rows — a score-0 indicator still cites the governing general law (#49).

The RDTII methodology wants an indicator with NO qualifying measure to appear in
the submission as a score-carrying row that names the relevant general framework
law with a short reason — not as a silently omitted row (and a bare enabling
power is not a measure, see :mod:`ardea.domain.relevance`). This module builds
that row from the per-economy ``general_laws:`` registry entry.

Honesty rules (mirrors the anti-hallucination stance):
* ``verbatim_snippet`` stays EMPTY — there is no provision to quote, and the
  engine never fabricates one. The rationale column explains the absence.
* ``discovery_tag`` is KNOWN — the general law comes from the Round-1 registry,
  so an absence row can never inflate the NEW-evidence count.
* ``needs_verification`` is True — "nothing found" is bounded by discovery
  recall (a crawl miss can masquerade as a real absence), so a human should
  confirm before the score-0 is treated as final. Pure / no I/O.
"""

from __future__ import annotations

from ardea.domain.discovery import parse_law_number
from ardea.domain.indicators import IndicatorSpec
from ardea.domain.models import Coverage, DiscoveryTag, IndicatorScore, OutputRow

_MAX_RATIONALE = 300  # methodology cap, same as ProvisionMapping.mapping_rationale

# Provenance marker on a synthesized absence row. A synthesized row belongs in the
# submission CSV (the methodology wants a cited score-0 row) but must NEVER count
# as discovered evidence — the eval gold-recall metric and the UI recall KPI filter
# on this so a discovery MISS is not silently scored as a HIT.
ABSENCE_SERVED_BY = "absence-synthesis"


def absence_row(
    country: str, spec: IndicatorSpec, score: IndicatorScore, general_law: dict[str, str]
) -> OutputRow:
    """One cited row for an indicator that yielded no accepted evidence.

    ``general_law`` is the economy's registry entry ({law, url}); the caller emits
    no row when none is configured (degrading to the previous omission)."""
    law = general_law.get("law", "")
    url = general_law.get("url", "")
    rationale = (
        f"No qualifying measure found for {spec.name}. {law} is the governing "
        f"framework for this domain; the score records that absence — it is not "
        f"evidence of a specific measure."
    )[:_MAX_RATIONALE]
    return OutputRow(
        economy=country.upper(),
        law_name=law,
        law_number=parse_law_number(law),
        last_amended="",
        pillar=int(spec.pillar),
        indicator_id=spec.code,
        coverage=Coverage.UNKNOWN,
        sector="",
        article_section="",  # nothing to cite at article level — never fabricated
        discovery_tag=DiscoveryTag.KNOWN,
        location_reference="",
        verbatim_snippet="",  # no provision exists to quote
        mapping_rationale=rationale,
        source_url=url,
        confidence=None,
        relevance=None,
        flag_for_review=False,  # an absence is not a legal-ambiguity signal…
        needs_verification=True,  # …but discovery recall bounds it: verify the lack
        source_urls=[url] if url else [],
        law_names=[law] if law else [],
        notes=f"absence_row: no qualifying evidence discovered; {score.rationale}",
        raw_context="",
        reasoning_trace=(
            "Synthesised absence row: the indicator scored with zero accepted "
            "in-scope evidence, so the general framework law is cited per the "
            "methodology (absence must name the governing law)."
        ),
        served_by=ABSENCE_SERVED_BY,
    )
