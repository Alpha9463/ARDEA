"""Buddhist-Era → CE date normalisation (#51)."""

from __future__ import annotations

import pytest

from ardea.domain.dates import be_year_to_ce, normalize_era_dates, parse_be_year
from ardea.domain.discovery import parse_last_amended


def test_be_year_to_ce() -> None:
    assert be_year_to_ce(2562) == 2019  # PDPA
    assert be_year_to_ce(2550) == 2007  # Computer-Related Crime Act
    assert be_year_to_ce(2545) == 2002


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Personal Data Protection Act B.E. 2562", 2019),
        ("Act B.E.2562", 2019),  # no space
        ("พ.ศ. 2562", 2019),  # Thai era marker
        ("Companies Act 1967", None),  # no B.E. token -> None
        ("", None),
    ],
)
def test_parse_be_year(text: str, expected: int | None) -> None:
    assert parse_be_year(text) == expected


def test_normalize_era_dates_annotates_and_preserves() -> None:
    assert normalize_era_dates("Act B.E. 2562") == "Act 2019 (B.E. 2562)"
    # A Gregorian year is untouched (no B.E. marker).
    assert normalize_era_dates("last amended in December 2021") == "last amended in December 2021"
    # Multiple markers each convert.
    assert "2019 (B.E. 2562)" in normalize_era_dates("PDPA B.E. 2562 and CCA B.E. 2550")


def test_parse_last_amended_converts_buddhist_era() -> None:
    # A Thai timeframe with a B.E. year yields the CE year, comparable with others.
    assert parse_last_amended("Since B.E. 2545, last amended in B.E. 2564") == "2021"
    # Gregorian path unchanged.
    assert parse_last_amended("Since 1996, last amended in December 2021") == "December 2021"
