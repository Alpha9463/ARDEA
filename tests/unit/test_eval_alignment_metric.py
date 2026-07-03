"""The eval alignment metric (precision proxy): of the gold indicators covered by
mining, how many cite the gold-expected instrument — with NEW-beyond-gold excluded
from the denominator so finding a valid law gold didn't list is never a penalty.
"""

from __future__ import annotations

from types import SimpleNamespace

from eval.gold import GoldProvision, GoldSet
from eval.run import _alignment, _same_instrument


def test_same_instrument_tolerates_punctuation_and_act_number() -> None:
    assert _same_instrument(
        "Personal Data Protection Act 2010", "Personal Data Protection Act (Act 709) 2010"
    )
    assert not _same_instrument("Companies Act 1967", "Personal Data Protection Act 2010")


def _row(code: str, law: str) -> SimpleNamespace:
    return SimpleNamespace(indicator_id=code, law_name=law, law_names=[law])


def _gold(rows: list[tuple[str, str]]) -> GoldSet:
    return GoldSet(
        country="XX",
        provisions=[
            GoldProvision(country="XX", indicator_code=c, raw_score=1.0, law=law) for c, law in rows
        ],
    )


def test_matching_instrument_counts_as_aligned() -> None:
    gold = _gold([("P6-I2", "Companies Act 1967")])
    rows = [_row("P6-I2", "Companies Act 1967")]
    aligned, alignable = _alignment(gold, rows, {"P6-I2"}, pillar=6)
    assert (aligned, alignable) == (1, 1)


def test_mismatched_instrument_is_not_aligned() -> None:
    gold = _gold([("P6-I2", "Companies Act 1967")])
    rows = [_row("P6-I2", "Some Unrelated Statute 2020")]
    aligned, alignable = _alignment(gold, rows, {"P6-I2"}, pillar=6)
    assert (aligned, alignable) == (0, 1)


def test_code_without_a_gold_law_is_not_alignable() -> None:
    # Gold names no specific law for the code -> excluded from the denominator
    # (NEW-beyond-gold is a feature, not a precision miss).
    gold = _gold([("P6-I2", "")])
    rows = [_row("P6-I2", "Something Found 2021")]
    aligned, alignable = _alignment(gold, rows, {"P6-I2"}, pillar=6)
    assert (aligned, alignable) == (0, 0)
