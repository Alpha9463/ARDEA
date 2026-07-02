"""Calibrated confidence (issue #36).

The calibrator pools the corroboration signals into a logistic over additive
log-odds. These tests pin the properties the methodology relies on: it is a
hard gate on verbatim failure, monotone in every corroboration signal, cuts
strongly on an NLI dissent, leans only weakly on the (over-confident) self-report,
and never collapses on the offline embedder's sub-threshold cosine.
"""

from __future__ import annotations

from ardea.domain.confidence import ConfidenceSignals, calibrate_confidence
from ardea.domain.models import ReviewStatus
from ardea.pipeline.nodes import AUTO_ACCEPT_CONFIDENCE, _legal_ambiguity_flag


def _sig(**overrides: object) -> ConfidenceSignals:
    base: dict[str, object] = {
        "verbatim_ok": True,
        "relevance": 0.6,
        "self_reported": 0.7,
        "classifier_agrees": None,
        "conflict_detected": False,
        "semantic": None,
        "keyword": None,
        "semantic_threshold": 0.45,
    }
    base.update(overrides)
    return ConfidenceSignals(**base)  # type: ignore[arg-type]


def test_bounds_and_determinism() -> None:
    a = calibrate_confidence(_sig(keyword=1.0, classifier_agrees=True))
    b = calibrate_confidence(_sig(keyword=1.0, classifier_agrees=True))
    assert a.value == b.value  # deterministic
    assert 0.0 <= a.value <= 1.0
    assert a.rationale  # explainable


def test_verbatim_failure_is_a_hard_zero() -> None:
    # Every other signal maximal, but a failed citation -> confidence 0.0.
    c = calibrate_confidence(
        _sig(
            verbatim_ok=False,
            relevance=1.0,
            self_reported=1.0,
            classifier_agrees=True,
            keyword=1.0,
            semantic=0.9,
        )
    )
    assert c.value == 0.0


def test_monotonic_in_keyword_relevance_and_semantic() -> None:
    low_kw = calibrate_confidence(_sig(keyword=0.1)).value
    high_kw = calibrate_confidence(_sig(keyword=0.9)).value
    assert high_kw > low_kw

    low_rel = calibrate_confidence(_sig(relevance=0.3)).value
    high_rel = calibrate_confidence(_sig(relevance=0.9)).value
    assert high_rel > low_rel

    # A stronger (above-threshold) cosine adds more evidence.
    weak_sem = calibrate_confidence(_sig(semantic=0.5)).value
    strong_sem = calibrate_confidence(_sig(semantic=0.9)).value
    assert strong_sem > weak_sem


def test_nli_agreement_ordering_and_disagreement_cuts_hard() -> None:
    agree = calibrate_confidence(_sig(keyword=1.0, classifier_agrees=True)).value
    abstain = calibrate_confidence(_sig(keyword=1.0, classifier_agrees=None)).value
    disagree = calibrate_confidence(_sig(keyword=1.0, classifier_agrees=False)).value
    assert agree > abstain > disagree
    # A dissent is a strong negative signal: it both drops below the abstain case
    # by a wide margin and pushes the score under 0.5.
    assert abstain - disagree > 0.3
    assert disagree < 0.5


def test_conflict_lowers_confidence() -> None:
    no_conflict = calibrate_confidence(_sig(keyword=1.0)).value
    conflict = calibrate_confidence(_sig(keyword=1.0, conflict_detected=True)).value
    assert conflict < no_conflict


def test_self_report_is_only_weak_evidence() -> None:
    # Swinging the self-report across its whole range moves the score far less than
    # a single derived signal (an NLI agreement), per the over-confidence literature.
    self_swing = (
        calibrate_confidence(_sig(self_reported=1.0)).value
        - calibrate_confidence(_sig(self_reported=0.0)).value
    )
    nli_swing = (
        calibrate_confidence(_sig(classifier_agrees=True)).value
        - calibrate_confidence(_sig(classifier_agrees=None)).value
    )
    assert self_swing < nli_swing


def test_uncorroborated_mapping_routes_to_review() -> None:
    # Verbatim-verified + in-scope + a confident self-report, but NO independent
    # corroboration -> below auto-accept (the issue's core: don't trust self-report).
    c = calibrate_confidence(_sig(self_reported=0.95, classifier_agrees=None))
    assert c.value < AUTO_ACCEPT_CONFIDENCE


def test_corroborated_mapping_auto_accepts() -> None:
    # The same mapping with a real keyword match clears the auto-accept line.
    c = calibrate_confidence(_sig(self_reported=0.7, keyword=1.0))
    assert c.value >= AUTO_ACCEPT_CONFIDENCE


def test_offline_subthreshold_cosine_does_not_collapse_confidence() -> None:
    # The offline hash embedder yields near-zero cosines that never reach the match
    # threshold; such a cosine must contribute nothing (== treating semantic as None),
    # so an otherwise well-corroborated offline mapping is unaffected.
    none_sem = calibrate_confidence(_sig(keyword=1.0, semantic=None)).value
    garbage_sem = calibrate_confidence(_sig(keyword=1.0, semantic=0.02)).value
    assert none_sem == garbage_sem
    assert garbage_sem >= AUTO_ACCEPT_CONFIDENCE


# --- #70: `Flag for Review` = legal-ambiguity, NOT below-auto-accept confidence ---


def test_below_auto_accept_alone_is_not_a_flag() -> None:
    # The core optics fix: a REVIEW row that is in-scope, non-garbled and only
    # below auto-accept confidence is NOT flagged (its conservatism is carried by
    # needs_verification instead), so flags stop firing on every precision-first row.
    assert _legal_ambiguity_flag(ReviewStatus.REVIEW, in_scope=True, ocr_garble=False) is False
    assert _legal_ambiguity_flag(ReviewStatus.AUTO_ACCEPT, in_scope=True, ocr_garble=False) is False


def test_substantive_triggers_still_flag() -> None:
    # The flag keeps its teeth for genuine legal-ambiguity / quality triggers.
    assert _legal_ambiguity_flag(ReviewStatus.CONFLICT, in_scope=True, ocr_garble=False) is True
    assert _legal_ambiguity_flag(ReviewStatus.REVIEW, in_scope=False, ocr_garble=False) is True
    assert _legal_ambiguity_flag(ReviewStatus.REVIEW, in_scope=True, ocr_garble=True) is True
    # A carve-out / garble that co-occurs with auto-accept confidence still flags.
    assert _legal_ambiguity_flag(ReviewStatus.AUTO_ACCEPT, in_scope=False, ocr_garble=False) is True
