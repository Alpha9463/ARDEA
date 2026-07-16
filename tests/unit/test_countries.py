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


def test_every_supported_economy_has_an_official_un_name() -> None:
    """_OFFICIAL duplicates _ALIASES' key set; drift would silently export a CODE.

    Adding an economy to _ALIASES alone would make official_name() fall through to
    the bare code ("VN"), which is a silently WRONG export, not a blank one.
    """
    from ardea.domain.countries import SUPPORTED, official_name

    for code in SUPPORTED:
        name = official_name(code)
        assert name != code, f"{code} has no official UN name mapped"
        assert name[0].isupper()
    # The UN name is not always the title-cased alias — this is why the map exists.
    assert official_name("LA") == "Lao People's Democratic Republic"
    assert official_name("RU") == "Russian Federation"
