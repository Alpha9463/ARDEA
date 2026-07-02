"""Round-2 economies mine REAL provisions offline (not just absence rows).

All seven Round-2 economies (TH / IN / ID / CN / RU / MN / LA) ship a bundled
English-translation fixture of their anchor law, wired as a binding ``legislation``
seed. This pins the full offline slice — discover -> extract -> chunk -> map ->
verbatim-gate -> Zone-3 score — so the demo shows article-level citations for
every Round-2 economy, and every mined excerpt is a genuine substring of its
source (the anti-hallucination guarantee).

Fully offline: bundled fixtures + the deterministic stub LLM, no organiser DB.
"""

from __future__ import annotations

import re

import pytest

from ardea.config import find_repo_root, get_settings
from ardea.container import build_container
from ardea.domain.models import Pillar
from ardea.pipeline import run_pipeline

_ANCHOR = {
    "TH": "Personal Data Protection Act B.E. 2562",
    "IN": "Digital Personal Data Protection Act 2023",
    "ID": "Law No. 27 on Personal Data Protection 2022",
    "CN": "Personal Information Protection Law 2021",
    "RU": "Federal Law No. 152-FZ on Personal Data",
    "MN": "Law on Personal Data Protection",
    "LA": "Law on Electronic Data Protection No. 25/NA 2017",
}
_FIXTURE = {
    "TH": "th_pdpa_2019_en.html",
    "IN": "in_dpdp_2023.html",
    "ID": "id_pdp_law_2022_en.html",
    "CN": "cn_pipl_2021.html",
    "RU": "ru_152fz.html",
    "MN": "mn_pdp_law.html",
    "LA": "la_edp_law_2017.html",
}

# (country, pillar, indicator codes we expect to be MINED from the anchor law).
# India's cross-border regime is a notified-restriction blacklist, so P6 has no
# mineable transfer condition offline (it stays absence-cited) — hence IN is P7.
_MINING_CASES = [
    ("TH", Pillar.CROSS_BORDER, {"P6-I4"}),  # s28 adequacy + s29 binding corporate rules
    ("TH", Pillar.DOMESTIC, {"P7-I1", "P7-I4"}),  # s19 consent, s41 DPO
    ("IN", Pillar.DOMESTIC, {"P7-I1", "P7-I4"}),  # s4/s6 consent, s10 DPO
    ("ID", Pillar.CROSS_BORDER, {"P6-I4"}),  # Art 56 adequacy
    ("ID", Pillar.DOMESTIC, {"P7-I1", "P7-I4"}),  # Art 20 legal basis, Art 53 DPO
    (
        "CN",
        Pillar.CROSS_BORDER,
        {"P6-I2", "P6-I4"},
    ),  # Art 40 local storage, Art 38 transfer conditions
    ("CN", Pillar.DOMESTIC, {"P7-I1", "P7-I4"}),  # Art 13 consent, Art 52 DPO
    ("RU", Pillar.CROSS_BORDER, {"P6-I2", "P6-I4"}),  # Art 18 data residency, Art 12 adequacy
    ("RU", Pillar.DOMESTIC, {"P7-I1", "P7-I4"}),  # Art 6 consent, Art 22 DPO
    ("MN", Pillar.CROSS_BORDER, {"P6-I4"}),  # Art 18 adequacy/consent
    ("MN", Pillar.DOMESTIC, {"P7-I1"}),  # Art 8 consent
    ("LA", Pillar.CROSS_BORDER, {"P6-I4"}),  # Art 27 adequacy/consent
    ("LA", Pillar.DOMESTIC, {"P7-I1"}),  # Art 14 consent
]


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _mined_rows(country: str, pillar: Pillar) -> list:
    result = run_pipeline(build_container(get_settings()), country, pillar)
    return [
        r
        for r in result.rows
        if not (r.notes or "").startswith("absence_row:") and r.served_by != "absence-synthesis"
    ]


@pytest.mark.parametrize(("cc", "pillar", "expected"), _MINING_CASES)
def test_offline_mines_anchor_law_provisions(cc: str, pillar: Pillar, expected: set[str]) -> None:
    mined = _mined_rows(cc, pillar)
    # The anchor law contributes at least the expected regulatory indicators
    # (the RCEP treaty row for P6-I5 is a separate, non-mined source).
    from_statute = [r for r in mined if r.law_name == _ANCHOR[cc]]
    assert from_statute, f"{cc} P{pillar.value}: expected mined provisions from {_ANCHOR[cc]}"
    got = {r.indicator_id for r in from_statute}
    assert expected <= got, f"{cc} P{pillar.value}: expected {expected}, mined {got}"

    for row in from_statute:
        # Article-level provisions were deferred in the known set, so a freshly
        # mined statute article is NEW discovery (the beyond-the-kit accuracy win).
        assert row.discovery_tag == "NEW", f"{cc}: {row.indicator_id} not tagged NEW"
        assert row.article_section, f"{cc}: {row.indicator_id} has no section locator"
        assert row.verbatim_snippet, f"{cc}: {row.indicator_id} has no verbatim excerpt"


@pytest.mark.parametrize("cc", ["TH", "IN", "ID", "CN", "RU", "MN", "LA"])
def test_mined_excerpts_are_verbatim_substrings(cc: str) -> None:
    """The anti-hallucination guarantee, end-to-end: every mined excerpt must be a
    real (whitespace-flexible) substring of the bundled source fixture."""
    fixture_text = _collapse(
        (find_repo_root() / "data" / "fixtures" / _FIXTURE[cc]).read_text(encoding="utf-8")
    )
    pillar = Pillar.CROSS_BORDER if cc == "ID" else Pillar.DOMESTIC
    mined = [r for r in _mined_rows(cc, pillar) if r.law_name == _ANCHOR[cc]]
    assert mined, f"{cc}: no mined statute rows to verify"
    for row in mined:
        assert _collapse(row.verbatim_snippet) in fixture_text, (
            f"{cc}: excerpt not a verbatim substring of the source — "
            f"{row.indicator_id}: {row.verbatim_snippet!r}"
        )
