"""Indicator registry loads both taxonomy profiles from the real config."""

from __future__ import annotations

from ardea.config import load_indicator_registry
from ardea.domain.models import Pillar


def test_guide_profile_has_ten_indicators() -> None:
    reg = load_indicator_registry("guide")
    assert reg.profile == "guide"
    assert len(reg.all()) == 10
    assert {s.code for s in reg.for_pillar(Pillar.CROSS_BORDER)} == {
        "P6-I1",
        "P6-I2",
        "P6-I3",
        "P6-I4",
        "P6-I5",
    }


def test_third_party_indicator_excluded_from_regulatory() -> None:
    reg = load_indicator_registry("guide")
    # P6-I5 (binding commitments) is sourced from TAPED, not statutes.
    regulatory = {s.code for s in reg.regulatory_for_pillar(Pillar.CROSS_BORDER)}
    assert "P6-I5" not in regulatory
    assert "P6-I1" in regulatory


def test_guide_weights_present() -> None:
    reg = load_indicator_registry("guide")
    p6i1 = reg.get("P6-I1")
    assert p6i1 is not None
    assert p6i1.weight == 0.38


def test_template_profile_loads() -> None:
    reg = load_indicator_registry("template")
    assert reg.profile == "template"
    p6i2 = reg.get("P6-I2")
    assert p6i2 is not None
    assert "adequacy" in p6i2.name.lower()
