"""Timor-Leste — the final round's 20-point BONUS economy, wired honestly.

TL has no comprehensive data-protection statute and no organiser gold sheet, so
the correct end-to-end result is: the constitutional guarantee (Section 38) mined
as a PARTIAL framework for 7.1, cited absence rows everywhere else, and real
pillar scores derived from that evidence — never a fabricated statute and never
the old hollow-economy score artifact.
"""

from __future__ import annotations

from dataclasses import replace

from ardea.config import get_settings, load_commitments, load_general_laws, load_known_provisions
from ardea.container import build_container
from ardea.domain.absence import ABSENCE_SERVED_BY
from ardea.domain.countries import normalize_country, official_name
from ardea.domain.models import DiscoveredSource, Pillar
from ardea.pipeline import run_pipeline

_CONSTITUTION = "Constitution of the Democratic Republic of Timor-Leste 2002"


def test_tl_normalizes_and_has_registry() -> None:
    assert normalize_country("timor-leste") == "TL"
    assert normalize_country("east timor") == "TL"
    assert official_name("TL") == "Timor-Leste"
    idx = load_known_provisions("TL")
    assert idx.urls_for("TL", _CONSTITUTION)
    gl = load_general_laws("TL")
    for pillar in (6, 7):
        assert gl[pillar]["law"] == _CONSTITUTION
    # Not an RCEP/CPTPP/DEPA party -> no commitments file; 6.5 degrades honestly.
    assert load_commitments("TL") is None


def test_tl_p7_mines_the_constitutional_guarantee() -> None:
    result = run_pipeline(build_container(get_settings()), "TL", Pillar.DOMESTIC)
    mined = [r for r in result.rows if r.served_by != ABSENCE_SERVED_BY and r.verbatim_snippet]
    assert mined, "Section 38 should mine as a real provision"
    s38 = next(r for r in mined if r.indicator_id == "P7-I1")
    assert "consent" in s38.verbatim_snippet.lower()
    assert "Section 38" in s38.article_section
    # Partial framework: a constitutional guarantee without an implementing law
    # must NOT score as a comprehensive framework (0.0) nor as no framework (1.0).
    assert result.pillar_score is not None
    p71 = next(s for s in result.pillar_score.indicators if s.code == "P7-I1")
    assert p71.score == 0.5


def test_tl_p6_is_honest_absence_rows_with_cited_general_law() -> None:
    result = run_pipeline(build_container(get_settings()), "TL", Pillar.CROSS_BORDER)
    regulatory = [r for r in result.rows if r.indicator_id != "P6-I5"]
    assert regulatory, "absence rows must still ship"
    assert all(r.served_by == ABSENCE_SERVED_BY for r in regulatory)
    assert all(r.law_name == _CONSTITUTION for r in regulatory)
    assert all(not r.verbatim_snippet for r in regulatory)  # nothing fabricated
    assert result.pillar_score is not None  # real sources were examined


def test_zero_source_run_suppresses_the_pillar_score() -> None:
    """An economy the engine could not even LOOK at must not get a plausible score
    (the old hollow-economy 0.62 artifact)."""

    class _NoSeeds:
        def seeds(self, country: str) -> list[DiscoveredSource]:
            return []

        def search(self, query: str, country: str, limit: int = 5) -> list[str]:
            return []

    container = replace(build_container(get_settings()), search=_NoSeeds())
    result = run_pipeline(container, "TL", Pillar.DOMESTIC)
    assert not result.sources
    assert result.pillar_score is None
