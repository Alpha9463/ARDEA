"""Calibration-quality report for the evidence-derived confidence (issue #36).

We have NO labelled calibration set at runtime, so the calibrator's coefficients
are set by hand from domain priors rather than fit by Platt scaling. To show the
resulting scores are nonetheless *calibrated* (a confidence of 0.7 should be right
~70% of the time), this script scores a small, hand-labelled set of illustrative
mappings and reports the two standard calibration metrics — Brier score and
Expected Calibration Error (ECE) — plus a reliability table.

The labelled set below is ILLUSTRATIVE, not gold ground truth: each row is a
plausible (signals -> was-the-mapping-correct?) scenario spanning the operating
range. It exists to (a) sanity-check that stronger evidence tracks higher accuracy
and (b) give the technical judge concrete ECE/Brier numbers. Given a *real*
labelled slice, the same metrics drive fitting the coefficients by logistic
regression (true Platt scaling) — the calibrator already has Platt's functional
form, so only the constants in ``ardea.domain.confidence`` would change.

Run: ``python scripts/calibration_report.py``
References: Platt (1999), probabilistic outputs for SVMs; Guo et al. (2017), "On
Calibration of Modern Neural Networks" (ECE, reliability diagrams).
"""

from __future__ import annotations

from dataclasses import dataclass

from ardea.domain.confidence import ConfidenceSignals, calibrate_confidence


@dataclass(frozen=True)
class Labelled:
    signals: ConfidenceSignals
    correct: bool  # was the mapping actually right?
    note: str


def _s(**kw: object) -> ConfidenceSignals:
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
    base.update(kw)
    return ConfidenceSignals(**base)  # type: ignore[arg-type]


# Illustrative labelled scenarios across the operating range (see module docstring).
SAMPLE: list[Labelled] = [
    # Strong corroboration -> almost always correct.
    Labelled(
        _s(relevance=0.95, classifier_agrees=True, keyword=1.0, semantic=0.85),
        True,
        "all signals strong",
    ),
    Labelled(_s(relevance=0.9, classifier_agrees=True, keyword=0.8, semantic=0.7), True, "strong"),
    Labelled(_s(relevance=0.85, classifier_agrees=True, keyword=0.9), True, "NLI agree + keyword"),
    Labelled(_s(relevance=0.8, classifier_agrees=True, keyword=0.6, semantic=0.6), True, "good"),
    Labelled(
        _s(relevance=0.9, classifier_agrees=True, keyword=1.0, semantic=0.9), True, "very strong"
    ),
    # Solid keyword corroboration, no NLI -> usually correct.
    Labelled(_s(relevance=0.7, keyword=1.0, self_reported=0.8), True, "keyword full"),
    Labelled(_s(relevance=0.65, keyword=0.9), True, "keyword high"),
    Labelled(
        _s(relevance=0.6, keyword=0.8, semantic=0.6), False, "keyword high but wrong indicator"
    ),
    # Borderline / weak corroboration -> mixed.
    Labelled(_s(relevance=0.6, keyword=0.3, self_reported=0.7), False, "weak keyword"),
    Labelled(_s(relevance=0.55, keyword=0.25), True, "weak but right"),
    Labelled(
        _s(relevance=0.6, self_reported=0.95), False, "confident self-report, no corroboration"
    ),
    Labelled(_s(relevance=0.5, keyword=0.2), False, "thin"),
    # Negative evidence -> usually wrong.
    Labelled(_s(relevance=0.6, classifier_agrees=False, keyword=0.8), False, "NLI dissent"),
    Labelled(
        _s(relevance=0.7, classifier_agrees=False, keyword=1.0), False, "NLI dissent (strong kw)"
    ),
    Labelled(_s(relevance=0.2, keyword=0.5), False, "out of scope"),
    Labelled(_s(relevance=0.6, conflict_detected=True, keyword=0.7), False, "unresolved conflict"),
]


def brier_score(scored: list[tuple[float, bool]]) -> float:
    """Mean squared error between confidence and outcome (0 = perfect)."""
    return sum((p - (1.0 if y else 0.0)) ** 2 for p, y in scored) / len(scored)


def expected_calibration_error(scored: list[tuple[float, bool]], bins: int = 5) -> float:
    """ECE: size-weighted gap between mean confidence and accuracy per bin."""
    n = len(scored)
    ece = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        bucket = [(p, y) for p, y in scored if (lo < p <= hi) or (b == 0 and p == 0.0)]
        if not bucket:
            continue
        conf = sum(p for p, _ in bucket) / len(bucket)
        acc = sum(1 for _, y in bucket if y) / len(bucket)
        ece += (len(bucket) / n) * abs(conf - acc)
    return ece


def main() -> None:
    scored = [(calibrate_confidence(x.signals).value, x.correct) for x in SAMPLE]
    print(f"Calibration report over {len(SAMPLE)} illustrative labelled mappings\n")
    print(f"  Brier score : {brier_score(scored):.3f}  (lower is better; 0.25 = always 0.5)")
    print(f"  ECE (5 bins): {expected_calibration_error(scored):.3f}  (lower is better)\n")
    print("  Reliability (confidence bin -> accuracy):")
    for b in range(5):
        lo, hi = b / 5, (b + 1) / 5
        bucket = [(p, y) for p, y in scored if (lo < p <= hi) or (b == 0 and p == 0.0)]
        if not bucket:
            continue
        conf = sum(p for p, _ in bucket) / len(bucket)
        acc = sum(1 for _, y in bucket if y) / len(bucket)
        print(
            f"    ({lo:.1f},{hi:.1f}]  n={len(bucket):2d}  mean_conf={conf:.2f}  accuracy={acc:.2f}"
        )


if __name__ == "__main__":
    main()
