"""Country normalisation tolerates codes, names, and typos."""

from __future__ import annotations

import pytest

from ardea.domain.countries import UnknownCountryError, normalize_country


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("SG", "SG"),
        ("sg", "SG"),
        ("Singapore", "SG"),
        ("  singapore ", "SG"),
        ("Singapoor", "SG"),  # typo -> fuzzy match
        ("australia", "AU"),
        ("Lao PDR", "LA"),
    ],
)
def test_resolves(raw: str, expected: str) -> None:
    assert normalize_country(raw) == expected


def test_unknown_raises() -> None:
    with pytest.raises(UnknownCountryError):
        normalize_country("Wakanda")
