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


@pytest.mark.parametrize(
    "text",
    [
        "expected to be 2025",  # English 'be' abutting a 2xxx year — NOT a B.E. marker
        "this will be 2024 soon",
        "shall be 2000 baht",
        "BE nimble in 2025",  # 'BE' not immediately before the year
    ],
)
def test_english_be_is_not_a_buddhist_era_marker(text: str) -> None:
    # Case-sensitive Latin branch: only an uppercase 'B.E.'/'BE' abbreviation counts,
    # so an ordinary lowercase 'be' before a year is never rewritten (regression).
    assert parse_be_year(text) is None
    assert normalize_era_dates(text) == text


def test_last_amended_not_corrupted_by_english_be() -> None:
    # Regression: this used to normalise 'be 2024' -> '1481 (B.E. 2024)' and emit the
    # garbage 'to 1481'. Now 'be' is not a B.E. marker, so nothing is rewritten and
    # no bogus date is extracted (safe empty rather than corrupt).
    assert parse_last_amended("Enacted 2015, last amended to be 2024") == ""
    # A real uppercase B.E. citation still converts correctly.
    assert parse_last_amended("last amended B.E. 2564") == "2021"
