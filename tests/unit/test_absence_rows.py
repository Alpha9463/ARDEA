"""Absence rows (#49): a no-evidence indicator ships a cited score-0 row.

The methodology wants an indicator with no qualifying measure to appear in the
submission citing the governing general law with a reason — not silently omitted.
Pins the honesty properties: no fabricated snippet, KNOWN tag (no NEW inflation),
needs_verification (discovery recall bounds an absence claim).
"""

from __future__ import annotations

import pytest

from ardea.config import load_general_laws, load_indicator_registry
from ardea.domain.absence import ABSENCE_SERVED_BY, absence_row
from ardea.domain.models import DiscoveryTag, OutputRow, PipelineResult
from ardea.domain.scoring import score_indicator


def _spec(code: str = "P6-I3"):
    spec = load_indicator_registry("guide").get(code)
    assert spec is not None
    return spec


@pytest.mark.parametrize(
    ("cc", "law_fragment"),
    [
        ("SG", "Personal Data Protection Act 2012"),
        ("AU", "Privacy Act 1988"),
        ("MY", "Personal Data Protection Act 2010"),
    ],
)
def test_general_laws_registry_covers_both_pillars(cc: str, law_fragment: str) -> None:
    laws = load_general_laws(cc)
    for pillar in (6, 7):
        assert laws[pillar]["law"] == law_fragment
        assert laws[pillar]["url"].startswith("https://")


def test_general_laws_absent_economy_degrades_to_empty() -> None:
    assert load_general_laws("XX") == {}


def test_absence_row_shape_and_honesty() -> None:
    spec = _spec()
    score = score_indicator(spec, [])  # no evidence
    row = absence_row("SG", spec, score, load_general_laws("SG")[6])

    assert row.indicator_id == spec.code and row.pillar == 6
    assert row.law_name == "Personal Data Protection Act 2012"
    assert row.source_url == "https://sso.agc.gov.sg/Act/PDPA2012"
    # Honesty: nothing is fabricated, nothing over-claimed.
    assert row.verbatim_snippet == "" and row.article_section == ""
    assert row.discovery_tag is DiscoveryTag.KNOWN
    assert row.needs_verification is True  # a crawl miss can masquerade as absence
    assert row.flag_for_review is False  # absence is not a legal-ambiguity signal
    # Methodology: a reason, capped at 300 chars, that names the general law.
    assert 0 < len(row.mapping_rationale) <= 300
    assert "Personal Data Protection Act 2012" in row.mapping_rationale
    assert row.notes.startswith("absence_row:")


def test_absence_row_rationale_carries_score_reason() -> None:
    spec = _spec()
    score = score_indicator(spec, [])
    row = absence_row("SG", spec, score, load_general_laws("SG")[6])
    assert score.rationale in row.notes  # the scorer's justification travels with the row


def test_no_absence_row_when_indicator_already_has_an_exported_row() -> None:
    """Regression (gate #79): an out-of-scope carve-out hit (government-data /
    enabling-power) is exported as a flagged REVIEW row but excluded from in-scope
    `evidence`. The absence loop must gate on EXPORTED rows, not just `evidence`, so
    such an indicator never gets BOTH a cited row and a contradictory absence row —
    a disjointness held by construction, not by offline-fixture luck."""
    from ardea.config import get_settings
    from ardea.container import build_container
    from ardea.domain.models import Pillar
    from ardea.pipeline.runner import _score_pillar

    container = build_container(get_settings())
    result = PipelineResult(country="SG", pillar=Pillar.CROSS_BORDER, taxonomy_profile="guide")
    # Simulate an out-of-scope-only indicator: an exported row exists for P6-I3, but
    # it contributed NO in-scope evidence (verified=[] => empty evidence for all).
    result.rows.append(
        OutputRow(
            economy="SG",
            law_name="Some Act 2020",
            indicator_id="P6-I3",
            article_section="Section 9",
            discovery_tag=DiscoveryTag.NEW,
            verbatim_snippet="the Minister may make regulations",
            source_url="https://sso.agc.gov.sg/Act/X",
            flag_for_review=True,
            needs_verification=True,
            notes="out_of_scope:enabling_power",
        )
    )
    _score_pillar(container, "SG", Pillar.CROSS_BORDER, [], result, include_third_party=True)

    absence = [r for r in result.rows if r.notes.startswith("absence_row:")]
    assert not any(
        r.indicator_id == "P6-I3" for r in absence
    ), "P6-I3 already has an exported row -> must NOT also get an absence row"


def test_absence_rows_excluded_from_discovered_evidence_by_marker() -> None:
    """Regression (gate #79 P1): absence rows carry ABSENCE_SERVED_BY so the eval
    gold-recall metric and the UI recall KPI can filter them out — a synthesized
    absence row for a gold indicator must never count as discovered coverage."""
    from ardea.config import get_settings
    from ardea.container import build_container
    from ardea.domain.models import Pillar
    from ardea.pipeline import run_pipeline

    result = run_pipeline(build_container(get_settings()), "SG", Pillar.CROSS_BORDER)
    absence = [r for r in result.rows if r.served_by == ABSENCE_SERVED_BY]
    assert absence, "expected an absence row offline (P6-I3)"
    # The recall filter both eval/run.py and App.tsx apply.
    evidenced = {r.indicator_id for r in result.rows if r.served_by != ABSENCE_SERVED_BY}
    for row in absence:
        assert row.indicator_id not in evidenced  # a miss, never a covered hit
