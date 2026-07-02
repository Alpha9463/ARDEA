"""Absence rows (#49): a no-evidence indicator ships a cited score-0 row.

The methodology wants an indicator with no qualifying measure to appear in the
submission citing the governing general law with a reason — not silently omitted.
Pins the honesty properties: no fabricated snippet, KNOWN tag (no NEW inflation),
needs_verification (discovery recall bounds an absence claim).
"""

from __future__ import annotations

import pytest

from ardea.config import load_general_laws, load_indicator_registry
from ardea.domain.absence import absence_row
from ardea.domain.models import DiscoveryTag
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
