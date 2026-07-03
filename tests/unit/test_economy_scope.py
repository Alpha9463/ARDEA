"""6.1's third scoring axis (#Z2-09): single-economy bans cap at 0.5.

The 6.1 rubric's own 0.5 band includes a ban/local-processing measure aimed at
"a single economy"; a general or multi-economy measure can score 1. The cap is
conservative — it fires only when the indicator's rubric names the case AND every
accepted evidence explicitly targets a single named economy, so unknown scope
(including the entire offline stub corpus) never changes a score.
"""

from __future__ import annotations

from ardea.config import load_indicator_registry
from ardea.domain.models import Coverage, DataType, EconomyScope
from ardea.domain.scoring import Evidence, score_indicator

_REGISTRY = load_indicator_registry()
_P61 = _REGISTRY.get("P6-I1")
_P62 = _REGISTRY.get("P6-I2")
assert _P61 is not None and _P62 is not None


def _ev(scope: EconomyScope) -> Evidence:
    return Evidence(
        text="The transfer of personal data to the named foreign state is prohibited.",
        coverage=Coverage.HORIZONTAL,
        data_type=DataType.PERSONAL,
        economy_scope=scope,
    )


def test_single_economy_ban_caps_at_half() -> None:
    # Personal + horizontal would normally score 1.0; a single-economy target caps it.
    score = score_indicator(_P61, [_ev(EconomyScope.SINGLE)])
    assert score.score == 0.5
    assert "single named economy" in score.rationale


def test_multi_economy_ban_scores_full() -> None:
    assert score_indicator(_P61, [_ev(EconomyScope.MULTIPLE)]).score == 1.0


def test_unknown_scope_never_caps() -> None:
    # The offline stub emits no scope — behavior must be unchanged.
    assert score_indicator(_P61, [_ev(EconomyScope.UNKNOWN)]).score == 1.0


def test_mixed_scope_does_not_cap() -> None:
    evs = [_ev(EconomyScope.SINGLE), _ev(EconomyScope.MULTIPLE)]
    assert score_indicator(_P61, evs).score == 1.0


def test_indicators_without_the_rubric_band_are_unaffected() -> None:
    # 6.2's 0.5 band says nothing about a single economy -> no cap even on SINGLE.
    assert score_indicator(_P62, [_ev(EconomyScope.SINGLE)]).score == 1.0
