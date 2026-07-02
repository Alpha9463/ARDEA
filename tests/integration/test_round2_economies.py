"""Round-2 target economies (Thailand / India / Indonesia) are fully wired.

Pins that the Round-2 build-out is coherent end-to-end offline: the registries +
general-law + commitments load, the authority seeds resolve, gold ingests from the
Round-2 Database when present, and a full offline run produces a methodology-valid
submission (cited absence rows + the RCEP treaty row) without a crash — even before
mined-provision fixtures exist.
"""

from __future__ import annotations

import pytest

from ardea.config import (
    get_settings,
    load_commitments,
    load_general_laws,
    load_known_provisions,
)
from ardea.container import build_container
from ardea.domain.countries import normalize_country
from ardea.domain.models import Pillar
from ardea.pipeline import run_pipeline

R2 = ["TH", "IN", "ID"]
_ANCHOR = {
    "TH": "Personal Data Protection Act B.E. 2562",
    "IN": "Digital Personal Data Protection Act 2023",
    "ID": "Law No. 27 on Personal Data Protection 2022",
}


@pytest.mark.parametrize(("cc", "name"), [("TH", "thailand"), ("IN", "india"), ("ID", "indonesia")])
def test_country_normalizes(cc: str, name: str) -> None:
    assert normalize_country(cc) == cc
    assert normalize_country(name) == cc  # full name resolves too


@pytest.mark.parametrize("cc", R2)
def test_registry_and_general_law_loaded(cc: str) -> None:
    idx = load_known_provisions(cc)
    # The anchor DP law reuses its official gov URL (law-level, offline mirror).
    assert idx.urls_for(cc, _ANCHOR[cc]), f"{cc}: anchor law has no reuse URL"
    gl = load_general_laws(cc)
    for pillar in (6, 7):
        assert gl[pillar]["law"] == _ANCHOR[cc]
        assert gl[pillar]["url"].startswith("http")


def test_commitments_polarity() -> None:
    # RCEP parties carry a (mixed) cross-border commitment; India does not.
    assert load_commitments("TH") is not None
    assert load_commitments("ID") is not None
    assert load_commitments("IN") is None  # not RCEP/CPTPP -> defaults to 6.5 scores 1


@pytest.mark.parametrize("cc", R2)
def test_authority_seeds_resolve(cc: str) -> None:
    container = build_container(get_settings())
    seeds = container.search.seeds(cc)
    assert seeds, f"{cc}: no discovery seeds"
    # Every seed host is judged authoritative by the gate (that is the point of the
    # per-economy domains: allowlist + the .go.th/.nic.in TLD suffixes).
    from ardea.domain.models import AuthorityStatus

    for seed in seeds:
        verdict = container.authority.judge(seed.url, cc)
        assert (
            verdict.status is AuthorityStatus.AUTHORITATIVE
        ), f"{cc}: {seed.url} not authoritative"


@pytest.mark.parametrize("cc", R2)
def test_offline_run_yields_cited_submission(cc: str) -> None:
    """No mined-provision fixtures yet, so discovery finds nothing — but the run
    must still succeed and emit a methodology-valid submission: cited score-0
    absence rows naming the anchor law (and, for RCEP parties, the 6.5 treaty row)."""
    result = run_pipeline(build_container(get_settings()), cc, Pillar.CROSS_BORDER)
    assert result.rows, f"{cc}: expected absence/commitment rows offline"
    absence = [r for r in result.rows if r.notes.startswith("absence_row:")]
    assert absence, f"{cc}: expected cited absence rows"
    assert all(r.law_name == _ANCHOR[cc] for r in absence)
    assert all(r.rdtii_score is not None for r in absence)  # scored by Zone-3
    assert result.pillar_score is not None


def test_gold_ingests_round2_when_present() -> None:
    """Round-2 gold loads from the organiser DB when it is present; skips cleanly
    (empty set, no error) on a bare clone where the untracked workbook is absent."""
    from eval.gold import load_gold

    g = load_gold("TH")
    if not g.provisions:
        pytest.skip("Round-2 Database not present (bare clone / CI)")
    assert g.codes_for_pillar(6) and g.codes_for_pillar(7)
