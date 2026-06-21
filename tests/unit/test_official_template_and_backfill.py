"""The submission CSV matches the official template, and Law Number / Last Amended
are parsed from the Round-1 inventory / title rather than left blank."""

from __future__ import annotations

import csv
from pathlib import Path

from ardea.config import find_repo_root
from ardea.domain.discovery import (
    KnownProvisionIndex,
    parse_last_amended,
    parse_law_number,
)
from ardea.domain.models import OFFICIAL_COLUMNS


def test_official_columns_match_the_xlsx_template() -> None:
    """OFFICIAL_COLUMNS must equal the header row of OUTPUT_TEMPLATE_31MAY.xlsx."""
    import pytest

    openpyxl = pytest.importorskip("openpyxl")
    tmpls = list((find_repo_root() / "Round 1 Submission Templates").glob("*.xlsx"))
    if not tmpls:
        pytest.skip("official template xlsx not present (untracked organiser file)")
    ws = openpyxl.load_workbook(tmpls[0]).active
    header = next(
        [c for c in row if c is not None]
        for row in ws.iter_rows(values_only=True)
        if (row[0] or "") == "Economy"
    )
    assert tuple(header) == OFFICIAL_COLUMNS


def test_parse_law_number_ignores_year_in_title() -> None:
    assert parse_law_number("Personal Data Protection Act 2012") == ""  # 2012 = year, not number
    assert parse_law_number("Companies Act 1967") == ""
    assert parse_law_number("Personal Data Protection Act 2010 (Act 709)") == "Act 709"
    assert parse_law_number("Income Tax Act 1967 (Act 53)") == "Act 53"
    assert parse_law_number("PDPA (Act 26 of 2012)") == "Act 26 of 2012"
    # UAE-style "(Federal/Decree-)Law No. N of YYYY" must keep the year, even though
    # "Law" sits left of the bare "No. N of YYYY" branch (leftmost match wins).
    assert parse_law_number("Federal Law No. 26 of 2000") == "Law No. 26 of 2000"
    assert parse_law_number("Decree-Law No. 13 of 2016") == "Law No. 13 of 2016"
    assert parse_law_number("Personal Data Protection Law No. 5/2017") == "Law No. 5/2017"


def test_parse_last_amended() -> None:
    assert (
        parse_last_amended("Since November 1996 last amended in December 2021") == "December 2021"
    )
    assert parse_last_amended("Since 2010") == ""  # never amended -> blank


def test_known_index_meta_for_from_inventory() -> None:
    idx = KnownProvisionIndex(
        known_laws=[
            {
                "country": "MY",
                "law": "Personal Data Protection Act 2010 (Act 709)",
                "url": "https://lom.agc.gov.my/akta/Act709",
                "timeframe": "Since June 2010 last amended in 2024",
            }
        ]
    )
    meta = idx.meta_for("MY", "Personal Data Protection Act 2010")
    assert meta.get("law_number") == "Act 709"
    assert meta.get("last_amended") == "2024"
    # a non-surveyed law has no meta
    assert idx.meta_for("MY", "Totally Unrelated Act 1999") == {}


def test_meta_for_prefers_most_specific_match() -> None:
    """When a bare title is a prefix of a year-suffixed one, the most specific
    (longest) surveyed entry backfills the row — not whichever was inserted first."""
    idx = KnownProvisionIndex(
        known_laws=[
            {"country": "MY", "law": "Personal Data Protection Act", "timeframe": "Since 1999"},
            {
                "country": "MY",
                "law": "Personal Data Protection Act 2010 (Act 709)",
                "timeframe": "Since June 2010 last amended in 2024",
            },
        ]
    )
    meta = idx.meta_for("MY", "Personal Data Protection Act 2010 (Act 709)")
    assert meta.get("law_number") == "Act 709"
    assert meta.get("last_amended") == "2024"


def test_extended_csv_written(tmp_path: Path) -> None:
    from ardea.config import get_settings
    from ardea.container import build_container
    from ardea.domain.models import OUTPUT_COLUMNS, Pillar
    from ardea.pipeline import run_pipeline
    from ardea.pipeline.export import write_outputs

    result = run_pipeline(build_container(get_settings()), "SG", Pillar.CROSS_BORDER)
    paths = write_outputs(result, tmp_path)
    with paths["csv"].open(encoding="utf-8") as fh:
        assert tuple(next(csv.reader(fh))) == OFFICIAL_COLUMNS
    with paths["csv_extended"].open(encoding="utf-8") as fh:
        assert tuple(next(csv.reader(fh))) == OUTPUT_COLUMNS
