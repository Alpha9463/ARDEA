"""The eval recall metric credits a *correctly reproduced genuine absence*.

A gold indicator ARDEA covers either by mining a provision or — when gold itself
found no measure — by emitting a synthesized absence row instead of a wrong
provision. The credit is polarity-aware: an inverted indicator (top score = "no
measure") whose gold score is 0 means the strongest framework is PRESENT, so it
must never be read as an absence. These pin that logic without touching the
organiser workbook (synthetic gold only).
"""

from __future__ import annotations

from eval.gold import GoldProvision, GoldSet
from eval.run import _genuine_absence_codes, _is_inverted

from ardea.config import load_indicator_registry

_REGISTRY = load_indicator_registry()


def _spec(code: str):
    spec = _REGISTRY.get(code)
    assert spec is not None, code
    return spec


def test_polarity_classification_matches_rubric() -> None:
    # Normal: top band = a measure EXISTS.
    assert not _is_inverted(_spec("P6-I3"))  # "At least one infrastructure requirement"
    assert not _is_inverted(_spec("P6-I1"))
    assert not _is_inverted(_spec("P7-I5"))
    # Inverted: top band = NO measure.
    assert _is_inverted(_spec("P7-I1"))  # "No comprehensive data-protection framework"
    assert _is_inverted(_spec("P7-I2"))  # "No cybersecurity legal framework"
    assert _is_inverted(_spec("P6-I5"))  # "commits to NO binding agreement"


def _gold(country: str, rows: list[tuple[str, float]]) -> GoldSet:
    return GoldSet(
        country=country,
        provisions=[
            GoldProvision(country=country, indicator_code=code, raw_score=score, law="X")
            for code, score in rows
        ],
    )


def test_normal_indicator_score_zero_is_a_genuine_absence() -> None:
    gold = _gold("XX", [("P6-I3", 0.0), ("P6-I2", 1.0)])
    absent = _genuine_absence_codes(gold, _REGISTRY, pillar=6)
    assert absent == {"P6-I3"}  # I2 has a real measure, so it is not an absence


def test_inverted_indicator_score_zero_is_presence_not_absence() -> None:
    # 7.2 score 0 = "dedicated cybersecurity framework exists" — a PRESENT measure.
    gold = _gold("XX", [("P7-I2", 0.0)])
    assert _genuine_absence_codes(gold, _REGISTRY, pillar=7) == set()
    # 7.2 score 1 = "no cybersecurity framework" — the genuine absence.
    gold_absent = _gold("XX", [("P7-I2", 1.0)])
    assert _genuine_absence_codes(gold_absent, _REGISTRY, pillar=7) == {"P7-I2"}


def test_any_positive_gold_row_disqualifies_absence() -> None:
    # Two gold rows for one code: one asserts a measure -> not a genuine absence.
    gold = _gold("XX", [("P6-I1", 0.0), ("P6-I1", 1.0)])
    assert _genuine_absence_codes(gold, _REGISTRY, pillar=6) == set()
