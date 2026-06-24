"""Calibrated, evidence-derived confidence (issue #36).

Why not the model's self-report? A large body of work shows LLM *verbalized*
confidence is systematically over-confident and poorly calibrated — RLHF trains
models to *sound* sure, and they spread high confidence too liberally, so a raw
self-report is close to uninformative (in AI mode it pins to ~1.0). Derived /
agreement-based signals are more trustworthy than a single self-assessment.
References:
* Xiong et al., "Can LLMs Express Their Uncertainty? An Empirical Evaluation of
  Confidence Elicitation in LLMs", ICLR 2024 — verbalized confidence is
  over-confident; agreement/consistency signals calibrate better.
* "A Survey on Uncertainty Quantification of LLMs" (arXiv:2412.05563) — taxonomy
  separating verbalized vs. derived/ensemble confidence.

What we do instead. We pool the corroboration signals the pipeline already
computes into a single probability. The standard recalibration tools map a score
to a probability with a logistic curve — **Platt scaling** fits a logistic
regression on a labelled hold-out (Platt, 1999); **isotonic regression** fits a
monotone step function but needs a lot of data and over-fits small sets; both
need a labelled calibration set we do NOT have at runtime. So we keep Platt's
*functional form* — a logistic over additive evidence — but set the coefficients
by hand from domain priors rather than fitting them online. Combining several
heterogeneous signals additively in log-odds space is exactly a **log-linear /
logarithmic opinion pool** (a Naive-Bayes log-likelihood-ratio aggregation),
which is monotone, deterministic and *externally Bayesian*. The coefficients live
as documented module constants so that, given a labelled slice, they can later be
re-fit by ordinary logistic regression (true Platt scaling) — see
``scripts/calibration_report.py`` which reports ECE / Brier on a labelled sample.

Design properties this buys us (the issue's hard constraints):
* **Deterministic + explainable.** Same signals -> same score; every signal's
  log-odds contribution is returned in ``rationale`` ("why is this 0.72?").
* **Graceful degradation.** A missing signal contributes *neutral* (zero)
  log-odds, so the abstaining NLI verifier (None, offline) and the unreliable
  offline cosine simply drop out instead of collapsing the score.
* **Semantic is positive-only and gated.** The offline hash embedder produces
  near-zero garbage cosines that never reach the match threshold, so semantic
  only ever *adds* evidence when it clears that threshold — below it, neutral.
  Offline confidence therefore never collapses on a meaningless cosine.
* **Verbatim is a hard gate, not soft evidence.** A failed verbatim check returns
  0.0 outright — the anti-hallucination invariant stays orthogonal to and strictly
  dominates the calibrated score.
* **Self-report is weak evidence.** It is included but down-weighted, per the
  literature above, so a flat ~1.0 AI-mode self-report cannot dominate; the score
  moves on the *derived* signals (relevance, NLI agreement, semantic, keyword).

Pure / no I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# --- Coefficients (additive log-odds; natural log) --------------------------
# A skeptical prior: a verbatim-verified quote is necessary but not sufficient to
# auto-accept — without independent corroboration a mapping should sit in REVIEW
# (calibrated < AUTO_ACCEPT_CONFIDENCE=0.75), honouring "don't trust the
# self-report alone". Corroboration (NLI agreement, a real semantic match, strong
# keyword overlap) is what lifts a mapping over the auto-accept line.
_PRIOR_LOGIT = -0.7
# A passing verbatim check is genuine positive evidence (the quote is real text).
_W_VERBATIM = 0.8
# In-scope relevance, centred at the in-scope threshold (0.5): in-scope adds
# evidence, out-of-scope (e.g. the government-data carve-out, ~0.2) subtracts it.
_W_RELEVANCE = 1.3
# The model's own (over-confident) self-report — deliberately the weakest lever.
_W_SELF_REPORT = 0.4
# An independent NLI second opinion is a strong, trustworthy signal. Disagreement
# cuts harder than agreement lifts (a dissent is a stronger error indicator);
# routing additionally forces such a mapping to CONFLICT.
_W_NLI_AGREE = 1.6
_W_NLI_DISAGREE = 2.8
# An article carrying both a prohibition and its exception is genuinely ambiguous.
_W_CONFLICT = 2.8
# A real semantic match (cosine at/above the embedder's match threshold), scaled
# by how far past the threshold it sits. Positive-only and gated (see module doc).
_W_SEMANTIC = 1.6
# Keyword overlap fraction — the one corroboration signal present in BOTH modes
# (Pass-1 admits on it), so it is the workhorse offline where cosine is inert.
_W_KEYWORD = 1.1

# Relevance pivot — matches ardea.domain.relevance.IN_SCOPE_THRESHOLD.
_RELEVANCE_PIVOT = 0.5


@dataclass(frozen=True)
class ConfidenceSignals:
    """The corroboration signals fed to the calibrator.

    Every field is something the pipeline already computes for a mapping; missing
    signals are expressed as ``None`` (NLI abstain, no Pass-1 candidate) and treated
    as neutral evidence, not as a penalty."""

    verbatim_ok: bool
    relevance: float  # in-scope relevance in [0, 1] (ardea.domain.relevance)
    self_reported: float  # the model's raw [0, 1] self-confidence
    classifier_agrees: bool | None  # NLI second opinion; None = abstain (offline)
    conflict_detected: bool
    semantic: float | None  # Pass-1 cosine; None when no candidate was threaded
    keyword: float | None  # Pass-1 keyword-overlap fraction [0, 1]
    semantic_threshold: float = 0.45  # the embedder's match threshold (gate)


@dataclass(frozen=True)
class CalibratedConfidence:
    """A calibrated [0, 1] confidence plus a human-readable why."""

    value: float
    rationale: str


def _sigmoid(x: float) -> float:
    # Numerically stable logistic — the inverse of the log-odds we accumulate.
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    ex = math.exp(x)
    return ex / (1.0 + ex)


def calibrate_confidence(signals: ConfidenceSignals) -> CalibratedConfidence:
    """Pool the corroboration signals into a calibrated probability in [0, 1].

    The signals are combined as additive log-odds (a log-linear opinion pool) and
    squashed through a logistic — the same shape Platt scaling produces, with
    documented coefficients in lieu of a runtime calibration set. Monotone in every
    signal (stronger corroboration -> higher confidence), deterministic, and
    explainable via the returned ``rationale``."""
    # Hard gate: a quote that is not verbatim in the source is a citation failure;
    # confidence is zero regardless of any other signal (anti-hallucination).
    if not signals.verbatim_ok:
        return CalibratedConfidence(0.0, "verbatim_check_failed -> confidence 0.0")

    parts: list[str] = []
    logit = _PRIOR_LOGIT + _W_VERBATIM
    parts.append(f"prior {_PRIOR_LOGIT:+.2f}; verbatim✓ {_W_VERBATIM:+.2f}")

    rel_term = _W_RELEVANCE * (signals.relevance - _RELEVANCE_PIVOT) * 2.0
    logit += rel_term
    parts.append(f"relevance {signals.relevance:.2f} {rel_term:+.2f}")

    self_term = _W_SELF_REPORT * (signals.self_reported - 0.5) * 2.0
    logit += self_term
    parts.append(f"self-report {signals.self_reported:.2f} {self_term:+.2f}")

    if signals.classifier_agrees is True:
        logit += _W_NLI_AGREE
        parts.append(f"NLI agree {_W_NLI_AGREE:+.2f}")
    elif signals.classifier_agrees is False:
        logit -= _W_NLI_DISAGREE
        parts.append(f"NLI disagree {-_W_NLI_DISAGREE:+.2f}")
    else:
        parts.append("NLI abstain +0.00")

    if signals.conflict_detected:
        logit -= _W_CONFLICT
        parts.append(f"conflict {-_W_CONFLICT:+.2f}")

    # Semantic: positive-only and gated on the embedder's match threshold, so the
    # offline hash embedder's sub-threshold cosines never subtract (see module doc).
    if signals.semantic is not None and signals.semantic >= signals.semantic_threshold:
        span = max(1e-6, 1.0 - signals.semantic_threshold)
        scaled = min(1.0, (signals.semantic - signals.semantic_threshold) / span)
        sem_term = _W_SEMANTIC * scaled
        logit += sem_term
        parts.append(f"semantic {signals.semantic:.2f} {sem_term:+.2f}")
    else:
        parts.append("semantic n/a +0.00")

    # Keyword overlap — positive-only corroboration (its absence is weak evidence,
    # not proof of error, so it never subtracts).
    if signals.keyword is not None and signals.keyword > 0.0:
        kw_term = _W_KEYWORD * signals.keyword
        logit += kw_term
        parts.append(f"keyword {signals.keyword:.2f} {kw_term:+.2f}")
    else:
        parts.append("keyword n/a +0.00")

    value = round(_sigmoid(logit), 4)
    rationale = f"{'; '.join(parts)} -> logit {logit:+.2f} -> {value:.3f}"
    return CalibratedConfidence(value, rationale)
