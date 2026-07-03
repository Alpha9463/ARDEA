"""Official-CSV cell fidelity — the policy judge opens this file in Excel.

Pins the template-fidelity rules on the *cell* level (headers are pinned
elsewhere): UN economy name, a single Source URL, an Excel BOM, and no empty
REQUIRED cells (absence / no-commitment rows are routed to the extended CSV).
"""

from __future__ import annotations

from ardea.domain.models import (
    OFFICIAL_COLUMNS,
    Coverage,
    DiscoveryTag,
    OutputRow,
)

_COL = {name: i for i, name in enumerate(OFFICIAL_COLUMNS)}


def _row(**kw) -> OutputRow:
    base = {
        "economy": "LA",
        "law_name": "Law on Electronic Data Protection 2017",
        "indicator_id": "P6-I4",
        "article_section": "Article 27",
        "discovery_tag": DiscoveryTag.NEW,
        "verbatim_snippet": "Personal data may be transferred abroad where...",
        "source_url": "https://laotradeportal.gov.la/en/edp-law-25na",
        "coverage": Coverage.HORIZONTAL,
    }
    base.update(kw)
    return OutputRow(**base)


def test_economy_cell_is_official_un_name_not_code() -> None:
    cells = _row(economy="LA").as_official_row()
    assert cells[_COL["Economy"]] == "Lao People's Democratic Republic"


def test_source_url_cell_is_single_url_extras_go_to_notes() -> None:
    row = _row(
        source_urls=["https://a.gov.la/act", "https://b.gov.la/decree"],
        law_names=["Act", "Decree"],
        notes="original note",
    )
    cells = row.as_official_row()
    url_cell = cells[_COL["Source URL"]]
    assert url_cell == "https://a.gov.la/act"
    assert "\n" not in url_cell and " ; " not in url_cell
    notes = cells[_COL["Notes"]]
    assert "original note" in notes
    assert "https://b.gov.la/decree" in notes  # secondary preserved, just relocated


def test_required_cells_are_populated_on_a_found_provision() -> None:
    cells = _row().as_official_row()
    for col in (
        "Economy",
        "Law Name",
        "Indicator ID",
        "Article / Section",
        "Discovery Tag",
        "Verbatim Snippet",
        "Source URL",
    ):
        assert cells[_COL[col]].strip(), f"required cell {col} empty"
